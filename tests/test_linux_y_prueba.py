"""
Ajustes por equipo para correr en Linux (VPS) y MODO_PRUEBA.

- NAVEGADOR, PERFIL_MONITOR y CHROMEDRIVER en config.py cambian navegador, perfil y driver
  sin tocar el script; sin ellos todo queda como en Windows.
- MODO_PRUEBA: lee y registra igual, pero no manda Telegram, no reserva ni escucha botones.
  Que no reserve dentro del bucle se prueba en test_bucle.py.
"""
import io
import os
import tempfile
import types
import unittest

import actualizador
from apoyo import CasoMonitor, cargar_monitor


class TestAjustesPorEquipo(CasoMonitor):

    def cargar(self, **ajustes):
        self.m = cargar_monitor(self._carpeta.name, **ajustes)
        return self.m

    def test_sin_ajustes_queda_como_en_windows(self):
        m = self.cargar()
        self.assertFalse(m.MODO_PRUEBA)
        self.assertIsNone(m.CHROMEDRIVER)
        self.assertTrue(m.PERFIL_NAVEGADOR.endswith("CometMonitorProfile"))
        self.assertTrue(m.RUTAS_NAVEGADOR[0].endswith("comet.exe"))

    def test_config_cambia_navegador_perfil_y_driver(self):
        m = self.cargar(NAVEGADOR="/usr/bin/chromium", PERFIL_MONITOR="/home/bot/perfil-monitor",
                        CHROMEDRIVER="/usr/bin/chromedriver")
        self.assertEqual(m.RUTAS_NAVEGADOR[0], "/usr/bin/chromium")
        self.assertEqual(m.PERFIL_NAVEGADOR, "/home/bot/perfil-monitor")
        self.assertEqual(m.CHROMEDRIVER, "/usr/bin/chromedriver")

    def test_lanzar_en_linux_no_usa_cmd(self):
        m = self.cargar(PERFIL_MONITOR="/home/bot/perfil-monitor")
        llamadas = []
        m.buscar_chrome = lambda: "/usr/bin/chromium"
        m.os = types.SimpleNamespace(name="posix")
        m.subprocess = types.SimpleNamespace(
            DEVNULL=-3, SubprocessError=Exception,
            run=lambda *a, **k: self.fail("en Linux no se usa cmd /c start"),
            Popen=lambda argumentos, **k: llamadas.append((argumentos, k)))
        self.assertTrue(m.lanzar_chrome())
        argumentos, opciones = llamadas[0]
        self.assertEqual(argumentos, ["/usr/bin/chromium", f"--remote-debugging-port={m.PUERTO_DEPURACION}",
                                      "--user-data-dir=/home/bot/perfil-monitor"])
        self.assertTrue(opciones["start_new_session"])

    def test_chromedriver_de_config_manda(self):
        m = self.cargar(CHROMEDRIVER="/usr/bin/chromedriver")
        servicios = []
        m.urllib = types.SimpleNamespace(request=types.SimpleNamespace(
            urlopen=lambda *a, **k: io.BytesIO(b'{"Browser": "Chrome/140.0.1.2"}')))
        m._chromedriver_para = lambda version: self.fail("no debe buscar en la cache")
        m._descargar_chromedriver = lambda version: self.fail("no debe descargar")
        m.Service = lambda executable_path=None: servicios.append(executable_path) or "servicio"

        class Driver:
            def __init__(self, service, options):
                pass

            def set_script_timeout(self, s):
                pass

            def set_page_load_timeout(self, s):
                pass
        m.webdriver = types.SimpleNamespace(Chrome=Driver)
        _, ruta = m._driver_en_puerto(9224)
        self.assertEqual(ruta, "/usr/bin/chromedriver")
        self.assertEqual(servicios, ["/usr/bin/chromedriver"])

    def test_modo_prueba_no_envia_telegram(self):
        m = self.cargar(MODO_PRUEBA=True)
        m.configurar_registro()

        async def no_enviar(*a, **k):
            self.fail("en MODO_PRUEBA no se envia Telegram")
        m.enviar_telegram = no_enviar
        self.assertTrue(m.enviar_notificacion("Hay boletas"))   # dado por entregado: no se reintenta
        self.assertIn("MODO_PRUEBA: aviso no enviado | Hay boletas", self.leer_registro())


class TestActualizadorEnModoPrueba(unittest.TestCase):

    def test_no_envia_telegram(self):
        import sys
        anterior = sys.modules.get("config")
        sys.modules["config"] = types.SimpleNamespace(MODO_PRUEBA=True)
        abrir = actualizador.urllib.request.urlopen
        actualizador.urllib.request.urlopen = lambda *a, **k: self.fail("en MODO_PRUEBA no se envia")
        try:
            self.assertTrue(actualizador.enviar_telegram("Monitor actualizado"))
        finally:
            actualizador.urllib.request.urlopen = abrir
            if anterior is None:
                sys.modules.pop("config", None)
            else:
                sys.modules["config"] = anterior

if __name__ == "__main__":
    unittest.main()
