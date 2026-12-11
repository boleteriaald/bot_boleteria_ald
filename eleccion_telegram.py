"""
Elegir desde Telegram que localidad reservar y cuantas boletas.

Cada aviso de disponibilidad de Ticketmaster o de Tuboleta (pagina "Mejor sitio") lleva un
boton por localidad. Al tocar una, el bot pregunta cuantas boletas; al elegir la cantidad, la
peticion queda en cola y el monitor la atiende antes de la siguiente URL: reserva en el Comet
de reserva hasta la pantalla de pago, igual que la reserva automatica. Nunca paga.

Escucha todo PC que no tenga ESCUCHAR_TELEGRAM = False en config.py (activo por defecto).
Telegram entrega cada pulsacion a UN solo oyente: con dos PC escuchando el mismo bot, se
pisan (error 409).

Se habla con la API de Telegram por HTTP (urllib + certifi), en un hilo aparte. Ninguna de
estas peticiones va a las boleteras.
"""
import json
import logging
import queue
import random
import ssl
import string
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import namedtuple

log = logging.getLogger("monitor")

CADUCIDAD = 30 * 60          # s que vale un boton de localidad
MAX_BOTONES = 12             # localidades por aviso (Telegram admite mas, el movil no)
LARGO_BOTON = 60             # caracteres del texto de un boton
ESPERA_LARGA = 50            # s de long polling en getUpdates
PAUSA_TRAS_ERROR = 5         # s antes de volver a preguntar a Telegram tras un fallo de red
PAUSA_TRAS_CONFLICTO = 30    # s si otro PC esta escuchando el mismo bot (409)

CANTIDADES = {
    "ticketmaster": [1, 2, 3, 4],             # el tope habitual por tarifa es 4
    "tuboleta": [1, 2, 4, 6, 8, 10],          # el selector de Tuboleta suele llegar a 6-10
}

Eleccion = namedtuple("Eleccion", "url plataforma localidad cantidad evento")


def contexto_tls():
    """Certificados de certifi, como el monitor (con los de Windows fallaba en el PC de casa)."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class Elector:

    def __init__(self, token, chat_id, llamar=None, reloj=time.time):
        self.token = token
        self.chat_id = str(chat_id)
        self.reloj = reloj
        self._llamar = llamar or self._llamar_http
        self.opciones = {}          # id -> dict(url, plataforma, localidad, evento, creada)
        self.cola = queue.Queue()
        self.cantidades_elegidas = set()   # message_id de preguntas de cantidad ya contestadas
        self.offset = None
        self._prefijo = "".join(random.choices(string.ascii_lowercase, k=3))   # distinto en cada arranque
        self._siguiente = 0
        self._ultimo_conflicto = 0.0

    # ------------------------------------------------------------- Telegram

    def _llamar_http(self, metodo, datos):
        url = f"https://api.telegram.org/bot{self.token}/{metodo}"
        espera = ESPERA_LARGA + 15 if metodo == "getUpdates" else 20
        cuerpo = urllib.parse.urlencode(
            {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in datos.items()}).encode()
        with urllib.request.urlopen(url, data=cuerpo, timeout=espera, context=contexto_tls()) as r:
            return json.loads(r.read().decode("utf-8"))

    def _llamar_sin_fallar(self, metodo, datos):
        try:
            return self._llamar(metodo, datos)
        except Exception:
            log.exception(f"ELECCION: Telegram {metodo} fallo")
            return None

    # ------------------------------------------------------------- botones

    def botones(self, url, plataforma, localidades, evento):
        """
        Registra un boton por localidad y devuelve [(texto, callback_data)], o None si no hay
        ninguna. Las opciones viejas se olvidan aqui.
        """
        ahora = self.reloj()
        self.opciones = {k: v for k, v in self.opciones.items() if ahora - v["creada"] < CADUCIDAD}
        filas = []
        for localidad in localidades[:MAX_BOTONES]:
            self._siguiente += 1
            ident = f"{self._prefijo}{self._siguiente}"
            self.opciones[ident] = {"url": url, "plataforma": plataforma, "localidad": localidad,
                                    "evento": evento, "creada": ahora}
            texto = localidad if len(localidad) <= LARGO_BOTON else localidad[:LARGO_BOTON - 1] + "…"
            filas.append((f"🎟️ {texto}", f"L|{ident}"))
        return filas or None

    def atender(self, actualizacion):
        """Procesa una actualizacion de getUpdates (solo pulsaciones de botones)."""
        consulta = actualizacion.get("callback_query")
        if not consulta:
            return
        mensaje = consulta.get("message") or {}
        chat = str((mensaje.get("chat") or {}).get("id", ""))
        if chat != self.chat_id:
            log.warning(f"ELECCION: pulsacion de un chat ajeno ({chat}); se ignora")
            return
        partes = (consulta.get("data") or "").split("|")
        opcion = self.opciones.get(partes[1]) if len(partes) > 1 else None
        if opcion is None or self.reloj() - opcion["creada"] >= CADUCIDAD:
            self._responder(consulta, "Esta opción caducó: usa el botón del aviso más reciente.")
            return

        if partes[0] == "L":
            cantidades = CANTIDADES.get(opcion["plataforma"], [1, 2, 3, 4])
            self._llamar_sin_fallar("sendMessage", {
                "chat_id": self.chat_id,
                "text": f"¿Cuántas boletas de {opcion['localidad']}?\n📌 {opcion['evento']}",
                "reply_markup": {"inline_keyboard": [
                    [{"text": str(n), "callback_data": f"C|{partes[1]}|{n}"} for n in cantidades]]},
            })
            self._responder(consulta, "")
        elif partes[0] == "C" and len(partes) == 3:
            id_mensaje = mensaje.get("message_id")
            if id_mensaje in self.cantidades_elegidas:
                self._responder(consulta, "Ya está en cola.")
                return
            self.cantidades_elegidas.add(id_mensaje)
            cantidad = int(partes[2])
            self.cola.put(Eleccion(opcion["url"], opcion["plataforma"], opcion["localidad"], cantidad,
                                   opcion["evento"]))
            log.warning(f"ELECCION: en cola {cantidad} x [{opcion['localidad']}] | {opcion['url']}")
            self._llamar_sin_fallar("editMessageText", {
                "chat_id": self.chat_id, "message_id": id_mensaje,
                "text": (f"⏳ Reservaré {cantidad} de {opcion['localidad']} en cuanto el monitor termine "
                         f"la página que está leyendo. Te aviso el resultado.\n📌 {opcion['evento']}"),
            })
            self._responder(consulta, "En cola")

    def _responder(self, consulta, texto):
        self._llamar_sin_fallar("answerCallbackQuery", {"callback_query_id": consulta.get("id"), "text": texto})

    def pendientes(self):
        """Elecciones en cola, en orden, vaciando la cola."""
        elegidas = []
        while True:
            try:
                elegidas.append(self.cola.get_nowait())
            except queue.Empty:
                return elegidas

    # ------------------------------------------------------------- escucha

    def escuchar_una_vez(self):
        """Una llamada a getUpdates; atiende lo que llegue."""
        datos = {"timeout": ESPERA_LARGA, "allowed_updates": ["callback_query"]}
        if self.offset is not None:
            datos["offset"] = self.offset
        try:
            respuesta = self._llamar("getUpdates", datos)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                if self.reloj() - self._ultimo_conflicto > 600:
                    log.error("ELECCION: otro PC esta escuchando este bot de Telegram (409). "
                              "Pon ESCUCHAR_TELEGRAM = False en los demas.")
                self._ultimo_conflicto = self.reloj()
                return PAUSA_TRAS_CONFLICTO
            log.warning(f"ELECCION: getUpdates HTTP {e.code}")
            return PAUSA_TRAS_ERROR
        except Exception as e:
            log.warning(f"ELECCION: getUpdates fallo ({type(e).__name__}: {e})")
            return PAUSA_TRAS_ERROR
        for actualizacion in (respuesta or {}).get("result", []):
            self.offset = actualizacion["update_id"] + 1
            try:
                self.atender(actualizacion)
            except Exception:
                log.exception("ELECCION: error atendiendo una pulsacion")
        return 0

    def escuchar(self, parar=None):
        """Bucle del hilo de escucha. `parar` (threading.Event) solo lo usan las pruebas."""
        log.info("ELECCION: escuchando botones de Telegram")
        while parar is None or not parar.is_set():
            pausa = self.escuchar_una_vez()
            if pausa:
                time.sleep(pausa)
