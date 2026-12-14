"""Aviso por sector suelto (306) en Tuboleta, leido del plano (pedido el 14-dic-2026)."""
import json
from unittest import mock

import reserva_tuboleta as rtb
import sectores_tuboleta as st
from apoyo import CasoMonitor

URL = "https://tbpg.checkout.tuboleta.com/selection/event/seat?perfId=1&table=1&productId=2"


def bloque(nombre, sectores, areas=False):
    elementos = [{"id": i, "name": {"es": s}} for i, s in enumerate(sectores, 100)]
    return {"name": {"es": nombre}, "blocks": [] if areas else elementos, "areas": elementos if areas else [],
            "areaBlocksAvailability": {str(e["id"]): {"availability": n, "availabilityResale": 0}
                                       for e, n in zip(elementos, sectores.values())}}


# Maluma, 14-dic-2026 (recortado): una en el 206 y en el 306; dos en el 308.
MALUMA = {"priceRangeCategories": [
    bloque("PLATEA", {"PLATEA": 122}, areas=True),
    bloque("SEGUNDO PISO PREFERENCIAL (202/218)", {"204": 1, "206": 1, "211": 2}),
    bloque("SEGUNDO PISO (202/218)", {"204": 3, "206": 0, "208": 11}),
    bloque("TERCER PISO (305-315)", {"305": 1, "306": 1, "308": 2, "309": 0, "313": 3}),
]}
TERCERO = "TERCER PISO (305-315) - sector "


class DriverPlano:
    """El registro de red del navegador: la respuesta llega tras `tarda` consultas."""
    title = "Plano"

    def __init__(self, datos, tarda=0):
        self.datos, self.tarda, self.visitas, self.cargada = datos, tarda, [], False

    def get(self, url):
        self.visitas.append(url)
        self.cargada = True
        self.current_url = url

    def get_log(self, tipo):
        if not self.cargada or self.datos is None:
            return []
        if self.tarda:
            self.tarda -= 1
            return []
        self.cargada = False
        return [{"message": json.dumps({"message": {"method": "Network.responseReceived", "params": {
            "requestId": "7", "response": {"url": "https://x/tnwr/v1/seatmap/availability?perfId=1"}}}})}]

    def execute_cdp_cmd(self, orden, args):
        return {"body": json.dumps(self.datos)}


class TestSectores(CasoMonitor):

    def leer(self, pedidos, datos=MALUMA, **kw):
        self.m.SECTORES_TUBOLETA = {URL: pedidos}
        self.driver = DriverPlano(datos, **kw)
        return self.m.verificar_sectores_tuboleta(self.driver, URL)[:2]

    def test_el_306_con_una_no_avisa_aunque_haya_en_los_vecinos(self):
        disponibles, agotadas = self.leer(["306"])
        self.assertEqual(disponibles, [])
        self.assertEqual(agotadas, [TERCERO + "306"])

    def test_el_306_con_dos_avisa_solo_de_el(self):
        datos = {"priceRangeCategories": [bloque("TERCER PISO (305-315)", {"305": 9, "306": 2})]}
        self.assertEqual(self.leer(["306"], datos)[0], [TERCERO + "306"])

    def test_agotado_el_bloque_cuenta_como_agotado_no_como_lectura_vacia(self):
        self.assertEqual(self.leer(["306"], {"priceRangeCategories": []}), ([], ["306"]))

    def test_rango_exige_dos_en_el_mismo_sector(self):
        self.assertEqual(self.leer(["305-315"])[0], [TERCERO + "308", TERCERO + "313"])

    def test_un_sector_repartido_en_dos_bloques(self):
        self.assertEqual(self.leer(["204"])[0], ["SEGUNDO PISO (202/218) - sector 204"])

    def test_por_nombre_de_bloque(self):
        self.assertEqual(self.leer(["PLATEA"])[0], ["PLATEA"])

    def test_numero_no_casa_con_el_nombre_del_bloque(self):
        self.assertFalse(st.pide("305", "TERCER PISO (305-315)", "306"))
        self.assertFalse(st.pide("30", "TERCER PISO (305-315)", "306"))

    def test_una_sola_carga_y_es_el_plano(self):
        self.leer(["306"], tarda=4)
        self.assertEqual(self.driver.visitas, [URL.replace("&table=1", "")])

    def test_si_el_plano_no_responde_es_lectura_vacia(self):
        self.assertEqual(self.leer(["306"], None), ([], []))

    def test_no_pasa_por_los_filtros_ni_lleva_botones(self):
        self.m.SECTORES_TUBOLETA = {URL: ["306"]}
        self.m.FILTROS_LOCALIDADES = {URL: ["206"]}
        self.assertEqual(self.m.filtrar_localidades([TERCERO + "306"], URL), [TERCERO + "306"])
        self.assertIsNone(self.m.plataforma_elegible(URL))

    def test_recuerda_cuantas_quedan_para_el_aviso(self):
        self.leer(["305-315"])
        self.assertEqual(self.m._QUEDAN[(URL, TERCERO + "313")], 3)


CERCA, LEJOS = "TERCER PISO (305-315)", "TERCER PISO (302-304/316-318)"


class TestReservaPorBloque(CasoMonitor):
    """Un sector con dos boletas reserva en su bloque (BabyMonster y tercer piso de Maluma)."""

    def setUp(self):
        super().setUp()
        self.m.SECTORES_TUBOLETA = {URL: ["301-319", "206"]}
        self.m.RESERVAR_TUBOLETA = {URL: ["TERCER PISO"]}
        self.m.navegador_reserva = lambda driver: ("navegador", None)

    def reservar(self, bloques):
        with mock.patch.object(self.m, "_tuboleta_en_pestana", return_value=rtb.Reserva(True, "x", cantidad=2)) as p:
            self.m.intentar_reserva_tuboleta(None, URL, bloques, "Maluma")
        return p

    def test_bloque_de(self):
        self.assertEqual(st.bloque_de(TERCERO + "308"), CERCA)
        self.assertEqual(st.bloque_de("PLATEA"), "PLATEA")

    def test_solo_el_bloque_con_dos_en_un_sector(self):
        p = self.reservar([LEJOS, "SEGUNDO PISO (202/218)"])
        p.assert_called_once_with("navegador", URL, [LEJOS], None, "Maluma", None, exacta=True, minimo=2)

    def test_los_sectores_que_no_son_del_tercer_piso_no_reservan(self):
        self.reservar(["SEGUNDO PISO PREFERENCIAL (202/218)"]).assert_not_called()

    def test_respeta_la_prioridad_configurada(self):
        self.m.RESERVAR_TUBOLETA = {URL: ["TRIBUNA", "TERCER PISO"]}
        self.assertEqual(self.reservar([CERCA, "TRIBUNA FAN SUR"]).call_args[0][2], ["TRIBUNA FAN SUR", CERCA])

    def test_en_el_bucle_un_bloque_ya_visto_no_reserva_otra_vez(self):
        self.m.configurar_registro()
        self.m.URLS_A_MONITOREAR = [URL]
        self.m.detectar_bloqueo = lambda driver: (False, None)
        self.m.obtener_nombre_evento = lambda driver: "Maluma"
        self.m.obtener_fecha_evento = lambda driver: None
        self.m.sesion_viva = lambda driver: True
        rondas = [["308", "313"], ["308", "313"], ["313", "315"], ["315"]]
        visitas, reservas = [], []

        def leer(driver, url):
            if len(visitas) == len(rondas):
                raise KeyboardInterrupt
            visitas.append(url)
            return [TERCERO + n for n in rondas[len(visitas) - 1]], [], url
        self.m.verificar_sectores_tuboleta = leer
        self.m.intentar_reserva_tuboleta = lambda driver, url, nuevas, nombre: reservas.append(nuevas)
        try:
            self.m.monitorear_urls(mock.Mock())
        except KeyboardInterrupt:
            pass
        self.assertEqual(len(visitas), len(rondas))
        self.assertEqual(reservas, [[CERCA]])
