"""
Verificacion de DataDome al LEER Tuboleta: pausa, aviso y vuelta a vigilar.

Antes, el captcha se leia como lectura vacia y la pagina se recargaba en cada ronda; en el
VPS (dic-2026) eso acabo en bloqueo duro. Ahora la pestana se deja a la persona, Tuboleta no
se visita hasta que se resuelva y solo se mira la pestana por el puerto de depuracion.
"""
import io
import json
from unittest import mock

from apoyo import CasoMonitor

T = "https://tbpg.checkout.tuboleta.com/selection/event/seat?perfId=1&table=1"
TM = "https://www.ticketmaster.co/event/a"
BLOQUEO = ("Access is temporarily restricted\nWe detected unusual activity from your device "
           "or network.\nAutomated (bot) activity on your network (IP 1.2.3.4)")
CAPTCHA = "Verification Required\nSlide right to complete the puzzle"


class Cambio:
    def __init__(self, navegador):
        self.n = navegador

    def new_window(self, tipo):
        nueva = f"P{len(self.n.pestanas)}"
        self.n.pestanas.append(nueva)
        self.n.actual = nueva

    def window(self, pestana):
        self.n.actual = pestana

    def frame(self, marco):
        self.n.en_marco = True

    def default_content(self):
        self.n.en_marco = False


class NavegadorFalso:
    """Lo minimo de un driver: pestanas, el iframe del captcha y su texto."""

    def __init__(self, captcha=False, texto=""):
        self.captcha = captcha
        self.texto = texto
        self.pestanas = ["MONITOR"]
        self.actual = "MONITOR"
        self.cerradas = []
        self.en_marco = False
        self.switch_to = Cambio(self)

    @property
    def current_window_handle(self):
        return self.actual

    def execute_script(self, js, *args):
        if "offsetWidth" in js:
            return self.captcha
        if "innerText" in js:
            return self.texto if self.en_marco else ""
        return None

    def find_element(self, *args):
        return "marco"

    def close(self):
        self.cerradas.append(self.actual)
        self.pestanas.remove(self.actual)


def lista_depuracion(*destinos):
    return io.BytesIO(json.dumps(list(destinos)).encode())


class TestVerificacionTuboleta(CasoMonitor):

    def setUp(self):
        super().setUp()
        self.m.configurar_registro()
        self.cargas = []
        self.m.navegar = lambda driver, url: self.cargas.append((driver.actual, url))

    # -- reconocerla ------------------------------------------------------------------------

    def test_sin_captcha_no_pausa_ni_avisa(self):
        n = NavegadorFalso(captcha=False)
        self.assertFalse(self.m.pausar_si_verificacion(n, T))
        self.assertEqual(self.m._VERIFICACION_TUBOLETA, {})
        self.assertEqual(self.enviados, [])
        self.assertEqual(n.pestanas, ["MONITOR"])

    def test_captcha_deja_la_pestana_sigue_en_otra_y_avisa(self):
        n = NavegadorFalso(captcha=True, texto=CAPTCHA)
        self.assertTrue(self.m.pausar_si_verificacion(n, T))
        v = self.m._VERIFICACION_TUBOLETA
        self.assertEqual(v["pestana"], "MONITOR")          # el captcha queda donde estaba
        self.assertNotEqual(n.actual, "MONITOR")           # el monitor sigue en otra pestana
        self.assertFalse(v["duro"])
        self.assertEqual(len(self.enviados), 1)
        self.assertIn("PIDE VERIFICAR", self.enviados[0])
        self.assertIn(T, self.enviados[0])
        self.assertFalse(n.en_marco)                      # vuelve del iframe

    def test_bloqueo_duro_se_distingue_del_captcha(self):
        n = NavegadorFalso(captcha=True, texto=BLOQUEO)
        self.assertTrue(self.m.pausar_si_verificacion(n, T))
        self.assertTrue(self.m._VERIFICACION_TUBOLETA["duro"])
        self.assertIn("BLOQUEÓ", self.enviados[0])
        self.assertIn("una sola carga cada 3 h", self.enviados[0])

    def test_bloqueo_duro_en_espanol(self):
        self.assertTrue(self.m.es_bloqueo_duro("El acceso está temporalmente restringido"))
        self.assertFalse(self.m.es_bloqueo_duro(CAPTCHA))
        self.assertFalse(self.m.es_bloqueo_duro(""))

    def test_url_de_tuboleta(self):
        self.assertTrue(self.m.es_url_tuboleta(T))
        self.assertTrue(self.m.es_url_tuboleta("https://pasala.checkout.tuboleta.com/x"))
        self.assertFalse(self.m.es_url_tuboleta(TM))

    # -- mirar sin tocar la pestana ---------------------------------------------------------

    def estado(self, *destinos):
        with mock.patch.object(self.m.urllib.request, "urlopen", return_value=lista_depuracion(*destinos)):
            return self.m.estado_pestana_verificacion("P0")

    def test_estado_por_el_puerto_de_depuracion(self):
        pagina = {"id": "P0", "type": "page", "url": T}
        captcha = {"id": "X", "type": "iframe", "parentId": "P0",
                   "url": "https://geo.captcha-delivery.com/captcha/?x=1"}
        otro = {"id": "Y", "type": "iframe", "parentId": "OTRA",
                "url": "https://geo.captcha-delivery.com/captcha/?x=2"}
        self.assertEqual(self.estado(pagina, captcha), "verificacion")
        self.assertEqual(self.estado(pagina), "resuelta")
        self.assertEqual(self.estado(pagina, otro), "resuelta")   # captcha de otra pestana
        self.assertEqual(self.estado(otro), "cerrada")

    def test_si_no_se_puede_mirar_sigue_en_pausa(self):
        with mock.patch.object(self.m.urllib.request, "urlopen", side_effect=OSError("sin puerto")):
            self.assertEqual(self.m.estado_pestana_verificacion("P0"), "verificacion")

    # -- pausa y vuelta ---------------------------------------------------------------------

    def pausar(self, texto=CAPTCHA):
        n = NavegadorFalso(captcha=True, texto=texto)
        self.m.pausar_si_verificacion(n, T)
        self.enviados.clear()
        return n

    def test_en_pausa_no_carga_nada_ni_cambia_de_pestana(self):
        n = self.pausar()
        monitor = n.actual
        self.m.estado_pestana_verificacion = lambda p: "verificacion"
        self.assertTrue(self.m.tuboleta_en_pausa(n))
        self.assertEqual(n.actual, monitor)
        self.assertEqual(self.cargas, [])
        self.assertEqual(self.enviados, [])

    def test_recordatorio_cada_30_min_mientras_siga_el_captcha(self):
        n = self.pausar()
        self.m.estado_pestana_verificacion = lambda p: "verificacion"
        self.reloj.ahora += 29 * 60
        self.m.tuboleta_en_pausa(n)
        self.assertEqual(self.enviados, [])
        self.reloj.ahora += 60
        self.m.tuboleta_en_pausa(n)
        self.assertEqual(len(self.enviados), 1)
        self.assertIn("Recordatorio (30 min", self.enviados[0])

    def test_resuelta_cierra_su_pestana_avisa_y_retoma(self):
        n = self.pausar()
        monitor = n.actual
        self.m.estado_pestana_verificacion = lambda p: "resuelta"
        self.reloj.ahora += 5 * 60
        self.assertFalse(self.m.tuboleta_en_pausa(n))
        self.assertEqual(n.cerradas, ["MONITOR"])
        self.assertEqual(n.actual, monitor)
        self.assertEqual(self.m._VERIFICACION_TUBOLETA, {})
        self.assertIn("resuelta", self.enviados[0])
        self.assertIn("5 min", self.enviados[0])

    def test_pestana_cerrada_por_la_persona_tambien_retoma(self):
        n = self.pausar()
        self.m.estado_pestana_verificacion = lambda p: "cerrada"
        self.assertFalse(self.m.tuboleta_en_pausa(n))
        self.assertEqual(n.cerradas, [])
        self.assertIn("cerrada", self.enviados[0])

    def test_bloqueo_duro_una_carga_de_prueba_cada_3_h(self):
        n = self.pausar(BLOQUEO)
        monitor = n.actual
        self.m.estado_pestana_verificacion = lambda p: "verificacion"
        self.reloj.ahora += 2 * 3600
        self.assertTrue(self.m.tuboleta_en_pausa(n))
        self.assertEqual(self.cargas, [])                  # aun no toca
        self.reloj.ahora += 3600
        self.assertTrue(self.m.tuboleta_en_pausa(n))      # sigue bloqueado
        self.assertEqual(self.cargas, [("MONITOR", T)])   # una carga, en la pestana del bloqueo
        self.assertEqual(n.actual, monitor)
        self.assertEqual(self.enviados, [])                # sin recordatorios: no hay nada que hacer
        self.m.tuboleta_en_pausa(n)
        self.assertEqual(len(self.cargas), 1)              # no repite hasta otras 3 h

    def test_bloqueo_duro_levantado_retoma(self):
        n = self.pausar(BLOQUEO)
        self.m.estado_pestana_verificacion = lambda p: "verificacion"
        n.captcha = False
        self.reloj.ahora += 3 * 3600
        self.assertFalse(self.m.tuboleta_en_pausa(n))
        self.assertIn("resuelta", self.enviados[0])

    def test_bloqueo_duro_que_pasa_a_captcha_avisa_para_resolverlo(self):
        n = self.pausar(BLOQUEO)
        self.m.estado_pestana_verificacion = lambda p: "verificacion"
        n.texto = CAPTCHA
        self.reloj.ahora += 3 * 3600
        self.assertTrue(self.m.tuboleta_en_pausa(n))
        self.assertFalse(self.m._VERIFICACION_TUBOLETA["duro"])
        self.assertIn("PIDE VERIFICAR", self.enviados[0])

    # -- MODO_PRUEBA ------------------------------------------------------------------------

    def test_en_modo_prueba_el_aviso_de_verificacion_si_sale(self):
        self.m.MODO_PRUEBA = True
        enviados = []

        async def telegram(mensaje, botones=None):
            enviados.append(mensaje)
            return True
        self.m.enviar_telegram = telegram
        self.assertTrue(self.m.avisar_verificacion("captcha"))
        self.assertEqual(enviados, ["captcha"])
        self.assertEqual(self.enviados, [])                # no pasa por enviar_notificacion


class DriverDelBucle:
    def __init__(self, nombre):
        self.nombre = nombre


class TestPausaEnElBucle(CasoMonitor):
    """Una ronda real: Tuboleta en pausa no se visita; lo demas sigue igual."""

    def setUp(self):
        super().setUp()
        self.m.configurar_registro()
        self.m.URLS_A_MONITOREAR = [T, TM]
        self.m.FILTROS_LOCALIDADES = {}
        self.m.SECTORES_TUBOLETA = {}
        self.m.detectar_bloqueo = lambda driver: (False, None)
        self.m.obtener_nombre_evento = lambda driver: "Evento"
        self.m.obtener_fecha_evento = lambda driver: None
        self.m.sesion_viva = lambda driver: True
        self.visitas = []

        def detector(driver, url):
            self.visitas.append(url)
            return [], [], url
        self.m.contar_localidades_disponibles = detector
        self.m.verificar_disponibilidad_ticketmaster = detector

    def correr(self, rondas):
        guardar_real = self.m.guardar_estado
        self.rondas = 0

        def guardar(estado):
            guardar_real(estado)
            self.rondas += 1
            if self.rondas >= rondas:
                raise KeyboardInterrupt
        self.m.guardar_estado = guardar
        try:
            self.m.monitorear_urls(DriverDelBucle("monitor"))
        except KeyboardInterrupt:
            pass

    def test_lectura_vacia_con_captcha_pausa_tuboleta_y_sigue_con_lo_demas(self):
        pausas = []
        self.m.pausar_si_verificacion = lambda driver, url: pausas.append(url) or True
        en_pausa = []
        self.m.tuboleta_en_pausa = lambda driver: bool(pausas) and not en_pausa.append(1)
        self.correr(3)
        self.assertEqual(pausas, [T])
        self.assertEqual(self.visitas.count(T), 1)         # solo la ronda que vio el captcha
        self.assertEqual(self.visitas.count(TM), 3)        # Ticketmaster, todas las rondas
        self.assertIn("Tuboleta en pausa por verificacion", self.leer_registro())

    def test_sin_captcha_todo_igual(self):
        self.m.pausar_si_verificacion = lambda driver, url: False
        self.m.tuboleta_en_pausa = lambda driver: False
        self.correr(2)
        self.assertEqual(self.visitas.count(T), 2)
        self.assertEqual(self.visitas.count(TM), 2)

    def test_ticketmaster_vacio_no_busca_captcha_de_tuboleta(self):
        miradas = []
        self.m.pausar_si_verificacion = lambda driver, url: miradas.append(url) or False
        self.m.tuboleta_en_pausa = lambda driver: False
        self.correr(1)
        self.assertEqual(miradas, [T])
