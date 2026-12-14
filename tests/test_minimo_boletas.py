"""MINIMO_BOLETAS: una boleta suelta no se avisa ni se reserva sola (pedido el 14-dic-2026)."""
import unittest

from selenium.webdriver.common.by import By

import apoyo  # noqa: F401  (pone la raiz del proyecto en sys.path)
import reserva_ticketmaster as rt
import reserva_tuboleta as tub
from apoyo import CasoMonitor

URL_TUB = "https://tbpgpal.checkout.tuboleta.com/selection/event/seat?perfId=1&table=1&productId=2"
URL_TM = "https://www.ticketmaster.co/event/prueba-venta-general"


def fila(categoria, opciones, agotada=False):
    return {"categoria": categoria, "tarifa": "PRECIO FULL", "nombre": categoria, "opciones": opciones,
            "agotada": agotada}


# BabyMonster, 14-dic-2026: una sola boleta en 207-213.
BABYMONSTER = [fila("TRIBUNA FAN SUR", [], True), fila("PLATEA", [1, 2, 3, 4, 5, 6]),
               fila("SEGUNDO PISO - 207-213", [1])]


class Elemento:
    def __init__(self, texto):
        self.text = texto

    def get_attribute(self, nombre):
        return ""


class DriverTuboleta:
    title, current_url = "Tuboleta", URL_TUB

    def __init__(self, filas, falla=False):
        self.filas, self.falla = filas, falla

    def get(self, url):
        pass

    def execute_script(self, script, *args):
        if script == tub.JS_FILAS:
            if self.falla:
                raise RuntimeError("js roto")
            return self.filas
        return None

    def find_elements(self, by, valor):
        return [Elemento(f["categoria"] + (" -\nAgotado" if f["agotada"] else "\nAutomático")) for f in self.filas]


class TestTuboleta(CasoMonitor):

    def leer(self, filas, **kw):
        return self.m.contar_localidades_disponibles(DriverTuboleta(filas, **kw), URL_TUB)[:2]

    def test_una_suelta_cuenta_como_agotada(self):
        disponibles, agotadas = self.leer(BABYMONSTER)
        self.assertEqual(disponibles, ["PLATEA"])
        self.assertIn("SEGUNDO PISO - 207-213", agotadas)

    def test_con_dos_si_avisa(self):
        self.assertEqual(self.leer([fila("SEGUNDO PISO - 207-213", [1, 2])])[0], ["SEGUNDO PISO - 207-213"])

    def test_cuenta_la_mayor_de_sus_tarifas(self):
        self.assertEqual(self.leer([fila("PLATEA", [1]), fila("PLATEA", [1, 2, 3])])[0], ["PLATEA"])

    def test_un_palco_se_vende_entero(self):
        self.assertEqual(self.leer([fila("PALCOS SPONSOR", [1])])[0], ["PALCOS SPONSOR"])

    def test_si_no_se_lee_la_cantidad_se_avisa(self):
        self.assertIn("SEGUNDO PISO - 207-213", self.leer(BABYMONSTER, falla=True)[0])

    def test_minimo_por_url_y_desactivado(self):
        self.m.MINIMO_POR_URL = {URL_TUB: 1}
        self.assertIn("SEGUNDO PISO - 207-213", self.leer(BABYMONSTER)[0])
        self.m.MINIMO_POR_URL = {URL_TUB: 8}
        self.assertEqual(self.leer(BABYMONSTER)[0], [])

    def test_texto_vacio_con_la_tabla_en_la_pagina_se_lee_igual(self):
        driver = DriverTuboleta(BABYMONSTER)
        driver.find_elements = lambda by, valor: [Elemento("") for _ in BABYMONSTER]
        disponibles, agotadas, _ = self.m.contar_localidades_disponibles(driver, URL_TUB)
        self.assertEqual(disponibles, ["PLATEA"])
        self.assertEqual(agotadas, ["TRIBUNA FAN SUR", "SEGUNDO PISO - 207-213"])

    def test_de_una_a_dos_boletas_avisa_como_nueva(self):
        estado, url = {}, URL_TUB
        una = self.leer([fila("PLATEA", [1])])[0]
        self.assertEqual(self.m.localidades_a_notificar(estado, url, una)[0], [])
        dos = self.leer([fila("PLATEA", [1, 2])])[0]
        self.assertEqual(self.m.localidades_a_notificar(estado, url, dos)[0], ["PLATEA"])


class DriverTicketmaster:
    title, current_url = "Ticketmaster", URL_TM

    def __init__(self, maximos):
        self.sectores = [{"nombre": n, "disponible": True, "maximo": m, "secciones": ["1"], "totalSecciones": 1}
                         for n, m in maximos.items()]

    def get(self, url):
        pass

    def execute_script(self, script, *args):
        return {"origen": "estado", "sectores": self.sectores} if "window.App" in script else None

    def find_element(self, by, valor):
        if by == By.TAG_NAME:
            return Elemento("Evento\nVer entradas")
        raise RuntimeError(valor)


class TestTicketmaster(CasoMonitor):

    def test_descarta_solo_el_sector_con_una(self):
        self.m.obtener_nombre_evento = lambda d: "Evento"
        driver = DriverTicketmaster({"Sur": 1, "Norte": 4, "Palco Oro": 10, "Sin dato": None, "Cero": 0})
        disponibles, agotadas, _ = self.m.verificar_disponibilidad_ticketmaster(driver, URL_TM)
        self.assertEqual(disponibles, ["Norte", "Palco Oro", "Sin dato", "Cero"])
        self.assertEqual(agotadas, ["Sur"])


class PaginaTuboleta:
    """Tabla falsa: acepta como mucho `quedan` boletas aunque el selector ofrezca mas."""
    detenida = False

    def __init__(self, filas, quedan):
        self._filas, self.quedan, self.marcada, self.enviadas = filas, quedan, 0, []

    def abrir(self):
        return True

    def filas(self):
        return self._filas

    def fijar_cantidad(self, nombre, n):
        self.marcada = n
        return n

    def anadir(self):
        self.enviadas.append(self.marcada)
        return self.marcada <= self.quedan, "respuesta"


class TestReservas(unittest.TestCase):

    def test_tuboleta_no_se_queda_con_una(self):
        pagina = PaginaTuboleta([fila("PLATEA", [1, 2, 3])], quedan=1)
        self.assertFalse(tub.reservar(pagina, ["PLATEA"], minimo=2).ok)
        self.assertEqual(pagina.enviadas, [3, 2])

    def test_tuboleta_palco_y_eleccion_por_telegram_si_aceptan_una(self):
        self.assertTrue(tub.reservar(PaginaTuboleta([fila("PALCO ORO", [1])], 1), ["PALCO"], minimo=2).ok)
        self.assertTrue(tub.reservar(PaginaTuboleta([fila("PLATEA", [1])], 1), ["PLATEA"]).ok)

    def test_que_se_vende_entero(self):
        for nombre in ("Palco Platino - Oriental", "PALCOS SPONSOR", "Suite 4", "MESA VIP"):
            self.assertTrue(rt.se_vende_entera(nombre), nombre)
        for nombre in ("PLATEA", "SEGUNDO PISO - 207-213", "Promesa"):
            self.assertFalse(rt.se_vende_entera(nombre), nombre)


if __name__ == "__main__":
    unittest.main()
