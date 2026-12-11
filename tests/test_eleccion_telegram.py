"""
Elegir localidad y cantidad desde Telegram: eleccion_telegram.Elector con la API de Telegram
simulada, y su uso dentro del bucle del monitor con la reserva simulada.
"""
import os
import sys
import urllib.error
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
import eleccion_telegram  # noqa: E402
from apoyo import CasoMonitor  # noqa: E402

CHAT = "1234"
TM = "https://www.ticketmaster.co/event/prueba"
TB = "https://tuboletapass.checkout.tuboleta.com/selection/event/seat?perfId=1&table=1&productId=2"


class Reloj:
    def __init__(self):
        self.ahora = 1000.0

    def __call__(self):
        return self.ahora


class TelegramFalso:
    def __init__(self):
        self.llamadas = []
        self.actualizaciones = []
        self.fallo = None

    def __call__(self, metodo, datos):
        self.llamadas.append((metodo, datos))
        if metodo == "getUpdates":
            if self.fallo:
                raise self.fallo
            lote, self.actualizaciones = self.actualizaciones, []
            return {"ok": True, "result": lote}
        return {"ok": True, "result": {}}

    def de(self, metodo):
        return [d for m, d in self.llamadas if m == metodo]


def pulsacion(update_id, data, chat=CHAT, message_id=50):
    return {"update_id": update_id, "callback_query": {
        "id": f"q{update_id}", "data": data,
        "message": {"message_id": message_id, "chat": {"id": int(chat)}}}}


class TestElector(unittest.TestCase):

    def setUp(self):
        self.tg = TelegramFalso()
        self.reloj = Reloj()
        self.el = eleccion_telegram.Elector("token", CHAT, llamar=self.tg, reloj=self.reloj)

    def elegir(self, localidad_idx, cantidad, message_id=77):
        botones = self.el.botones(TM, "ticketmaster", ["Platea A", "Platea B"], "Evento X")
        dato = botones[localidad_idx][1]
        self.tg.actualizaciones = [pulsacion(1, dato)]
        self.el.escuchar_una_vez()
        pregunta = self.tg.de("sendMessage")[-1]
        dato_cantidad = next(b["callback_data"] for b in pregunta["reply_markup"]["inline_keyboard"][0]
                             if b["text"] == str(cantidad))
        self.tg.actualizaciones = [pulsacion(2, dato_cantidad, message_id=message_id)]
        self.el.escuchar_una_vez()

    def test_un_boton_por_localidad(self):
        botones = self.el.botones(TM, "ticketmaster", ["Platea A", "Platea B"], "Evento X")
        self.assertEqual([t for t, _ in botones], ["🎟️ Platea A", "🎟️ Platea B"])
        self.assertTrue(all(len(d.encode()) <= 64 for _, d in botones))     # limite de Telegram

    def test_sin_localidades_no_hay_botones(self):
        self.assertIsNone(self.el.botones(TM, "ticketmaster", [], "Evento X"))

    def test_elegir_localidad_pregunta_la_cantidad_y_la_cantidad_queda_en_cola(self):
        self.elegir(1, 3)
        pregunta = self.tg.de("sendMessage")[0]
        self.assertIn("¿Cuántas boletas de Platea B?", pregunta["text"])
        self.assertEqual([b["text"] for b in pregunta["reply_markup"]["inline_keyboard"][0]],
                         ["1", "2", "3", "4"])
        self.assertEqual(self.el.pendientes(),
                         [eleccion_telegram.Eleccion(TM, "ticketmaster", "Platea B", 3, "Evento X")])
        self.assertEqual(self.el.pendientes(), [])                         # la cola se vacia
        self.assertIn("Reservaré 3 de Platea B", self.tg.de("editMessageText")[0]["text"])
        self.assertEqual(len(self.tg.de("answerCallbackQuery")), 2)        # sin reloj de arena colgado

    def test_tuboleta_ofrece_mas_cantidades(self):
        botones = self.el.botones(TB, "tuboleta", ["PLATEA"], "Evento")
        self.tg.actualizaciones = [pulsacion(1, botones[0][1])]
        self.el.escuchar_una_vez()
        opciones = [b["text"] for b in self.tg.de("sendMessage")[0]["reply_markup"]["inline_keyboard"][0]]
        self.assertEqual(opciones, ["1", "2", "4", "6", "8", "10"])

    def test_dos_toques_en_la_misma_pregunta_encolan_una_vez(self):
        self.elegir(0, 2, message_id=77)
        dato = next(b["callback_data"] for b in self.tg.de("sendMessage")[0]["reply_markup"]["inline_keyboard"][0]
                    if b["text"] == "4")
        self.tg.actualizaciones = [pulsacion(3, dato, message_id=77)]
        self.el.escuchar_una_vez()
        self.assertEqual(len(self.el.pendientes()), 1)

    def test_otro_chat_no_puede_reservar(self):
        botones = self.el.botones(TM, "ticketmaster", ["Platea A"], "Evento X")
        self.tg.actualizaciones = [pulsacion(1, botones[0][1], chat="999")]
        self.el.escuchar_una_vez()
        self.assertEqual(self.tg.de("sendMessage"), [])
        self.assertEqual(self.el.pendientes(), [])

    def test_un_boton_caducado_no_reserva(self):
        botones = self.el.botones(TM, "ticketmaster", ["Platea A"], "Evento X")
        self.reloj.ahora += eleccion_telegram.CADUCIDAD + 1
        self.tg.actualizaciones = [pulsacion(1, botones[0][1])]
        self.el.escuchar_una_vez()
        self.assertEqual(self.tg.de("sendMessage"), [])
        self.assertIn("caducó", self.tg.de("answerCallbackQuery")[0]["text"])

    def test_un_boton_de_antes_de_reiniciar_no_reserva(self):
        botones = self.el.botones(TM, "ticketmaster", ["Platea A"], "Evento X")
        otro = eleccion_telegram.Elector("token", CHAT, llamar=self.tg, reloj=self.reloj)
        self.tg.actualizaciones = [pulsacion(1, botones[0][1])]
        otro.escuchar_una_vez()
        self.assertEqual(otro.pendientes(), [])
        self.assertIn("caducó", self.tg.de("answerCallbackQuery")[0]["text"])

    def test_confirma_lo_recibido_con_offset(self):
        self.tg.actualizaciones = [pulsacion(41, "L|nada")]
        self.el.escuchar_una_vez()
        self.el.escuchar_una_vez()
        self.assertEqual(self.tg.de("getUpdates")[1]["offset"], 42)

    def test_un_fallo_de_red_no_tumba_la_escucha(self):
        self.tg.fallo = OSError("sin red")
        self.assertEqual(self.el.escuchar_una_vez(), eleccion_telegram.PAUSA_TRAS_ERROR)

    def test_otro_pc_escuchando_el_mismo_bot(self):
        self.tg.fallo = urllib.error.HTTPError("u", 409, "Conflict", None, None)
        self.assertEqual(self.el.escuchar_una_vez(), eleccion_telegram.PAUSA_TRAS_CONFLICTO)


class TestEnElMonitor(CasoMonitor):

    def setUp(self):
        super().setUp()
        self.m.configurar_registro()
        self.tg = TelegramFalso()
        self.m.ELECTOR = eleccion_telegram.Elector("token", CHAT, llamar=self.tg)
        self.m.URLS_A_MONITOREAR = [TM]
        self.m.FILTROS_LOCALIDADES = {}
        self.m.RESERVAR_TICKETMASTER = {}
        self.m.detectar_bloqueo = lambda driver: (False, None)
        self.m.obtener_nombre_evento = lambda driver: "Evento X"
        self.m.obtener_fecha_evento = lambda driver: None
        self.m.sesion_viva = lambda driver: True
        self.m.verificar_disponibilidad_ticketmaster = lambda driver, url: (["Platea A", "Platea B"], [], url)
        self.botones_enviados = []

        def enviar(mensaje, botones=None):
            self.enviados.append(mensaje)
            self.botones_enviados.append(botones)
            return True
        self.m.enviar_notificacion = enviar
        self.reservas = []
        self.m.navegador_reserva = lambda driver: ("navegador", None)

        def reservar(navegador, url, sectores, maximo, palabras, excluir=()):
            self.reservas.append((url, sectores, maximo))
            return self.m.reserva_ticketmaster.Reserva(True, sectores[0], cantidad=maximo, pedidas=maximo)
        self.m._reserva_en_pestana = reservar

    def una_ronda(self, rondas=1):
        guardar_real = self.m.guardar_estado
        cuenta = [0]

        def guardar(estado):
            guardar_real(estado)
            cuenta[0] += 1
        self.m.guardar_estado = guardar
        original = self.m.verificar_disponibilidad_ticketmaster
        visitas = [0]

        def detector(driver, url):
            visitas[0] += 1
            if visitas[0] > rondas:
                raise KeyboardInterrupt
            return original(driver, url)
        self.m.verificar_disponibilidad_ticketmaster = detector
        try:
            self.m.monitorear_urls(type("D", (), {})())
        except KeyboardInterrupt:
            pass

    def test_el_aviso_lleva_un_boton_por_localidad(self):
        self.una_ronda()
        self.assertEqual([t for t, _ in self.botones_enviados[0]], ["🎟️ Platea A", "🎟️ Platea B"])
        self.assertIn("Toca una localidad", self.enviados[0])

    def test_sin_escucha_el_aviso_no_cambia(self):
        self.m.ELECTOR = None
        self.una_ronda()
        self.assertEqual(self.botones_enviados, [None])
        self.assertNotIn("Toca una localidad", self.enviados[0])

    def test_lo_elegido_se_reserva_antes_de_la_siguiente_url(self):
        self.m.ELECTOR.cola.put(eleccion_telegram.Eleccion(TM, "ticketmaster", "Platea B", 2, "Evento X"))
        self.una_ronda()
        self.assertEqual(self.reservas, [(TM, ["Platea B"], 2)])
        self.assertTrue(any("RESERVA LISTA" in m for m in self.enviados))

    def test_tuboleta_reserva_por_nombre_exacto(self):
        llamadas = []

        def tuboleta(navegador, url, palabras, maximo, nombre_evento="Evento", total=None, exacta=False):
            llamadas.append((palabras, maximo, exacta))
            return self.m.reserva_tuboleta.Reserva(True, sector=palabras[0], cantidad=maximo, pedidas=maximo)
        self.m._tuboleta_en_pestana = tuboleta
        self.m.reservar_elegida(None, eleccion_telegram.Eleccion(TB, "tuboleta", "PALCOS SPONSOR", 4, "Evento"))
        self.assertEqual(llamadas, [(["PALCOS SPONSOR"], 4, True)])

    def test_sin_navegador_de_reserva_avisa_el_motivo(self):
        self.m.navegador_reserva = lambda driver: (None, "el navegador de reserva no responde")
        self.m.reservar_elegida(None, eleccion_telegram.Eleccion(TM, "ticketmaster", "Platea A", 2, "Evento X"))
        self.assertEqual(self.reservas, [])
        self.assertIn("no responde", self.enviados[-1])

    def test_solo_ticketmaster_y_tuboleta_asientos_tienen_botones(self):
        self.assertEqual(self.m.plataforma_elegible(TM), "ticketmaster")
        self.assertEqual(self.m.plataforma_elegible(TB), "tuboleta")
        self.assertIsNone(self.m.plataforma_elegible(
            "https://tbpgpal.checkout.tuboleta.com/selection/event/date?productId=1"))
        self.assertIsNone(self.m.plataforma_elegible(
            "https://pasala.checkout.tuboleta.com/selection/resale/item?performanceId=1"))


class TestTuboletaExacta(unittest.TestCase):

    def test_el_nombre_exacto_va_antes_que_el_que_lo_contiene(self):
        import reserva_tuboleta
        filas = [{"categoria": "PALCOS SPONSOR - INDIVIDUAL", "opciones": [1]},
                 {"categoria": "PALCOS SPONSOR", "opciones": [1]}]
        self.assertEqual(reserva_tuboleta.ordenar_categorias(filas, ["PALCOS SPONSOR"], exacta=True),
                         ["PALCOS SPONSOR", "PALCOS SPONSOR - INDIVIDUAL"])
        self.assertEqual(reserva_tuboleta.ordenar_categorias(filas, ["PALCOS SPONSOR"]),
                         ["PALCOS SPONSOR - INDIVIDUAL", "PALCOS SPONSOR"])     # sin cambio


if __name__ == "__main__":
    unittest.main()
