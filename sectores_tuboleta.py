"""
Boletas por SECTOR en Tuboleta (306, 206...), no por bloque ("TERCER PISO (305-315)").

La tabla "Mejor sitio" (`...&table=1`) solo da el bloque entero. El plano del mismo evento (la misma
URL sin `table=1`) recibe de `/tnwr/v1/seatmap/availability` cuantas boletas quedan en cada sector:

    priceRangeCategories[].name.es                    "TERCER PISO (305-315)"
    priceRangeCategories[].blocks[] / areas[]         {id, name.es: "306"}  (areas: "PLATEA")
    priceRangeCategories[].areaBlocksAvailability     {id: {availability: 1}}

Leido en vivo el 14-dic-2026 (Maluma, Movistar Arena). Un bloque agotado no sale en la lista.

Aqui no se pide nada aparte: el monitor abre el plano EN LUGAR de la tabla (una carga, como siempre)
y se lee la respuesta que la propia pagina recibio, del registro de red del navegador. Hace falta que
el driver se cree con `goog:loggingPrefs` = {"performance": "ALL"}.
"""
import json
import re
import time
import urllib.parse

from reserva_ticketmaster import _normalizar

RUTA_DISPONIBILIDAD = "/seatmap/availability"
ESPERA_MINIMA = 3       # s tras la carga, los mismos que en las demas paginas
ESPERA_PLANO = 15       # s maximos hasta que el plano reciba la disponibilidad


def url_plano(url):
    """La misma seleccion con el plano en vez de la tabla (sin table=1)."""
    partes = urllib.parse.urlsplit(url)
    consulta = [(k, v) for k, v in urllib.parse.parse_qsl(partes.query, keep_blank_values=True) if k != "table"]
    return urllib.parse.urlunsplit(partes._replace(query=urllib.parse.urlencode(consulta)))


def _respuestas(driver):
    """Ids de las respuestas de disponibilidad recibidas desde la ultima consulta."""
    ids = []
    for entrada in driver.get_log("performance"):
        evento = json.loads(entrada["message"])["message"]
        if evento.get("method") == "Network.responseReceived":
            if RUTA_DISPONIBILIDAD in evento["params"]["response"]["url"]:
                ids.append(evento["params"]["requestId"])
    return ids


def leer_plano(driver, url, cargar, reloj=time):
    """Abre el plano y devuelve su disponibilidad (dict), o None si no llego."""
    driver.get_log("performance")          # se descarta lo de las paginas anteriores
    cargar(driver, url_plano(url))
    inicio = reloj.time()
    reloj.sleep(ESPERA_MINIMA)
    while True:
        for peticion in _respuestas(driver):
            try:
                cuerpo = driver.execute_cdp_cmd("Network.getResponseBody", {"requestId": peticion})["body"]
                datos = json.loads(cuerpo)
            except Exception:
                continue                   # aun sin cuerpo, o no es JSON: se espera a otra
            if "priceRangeCategories" in datos:
                return datos
        if reloj.time() - inicio >= ESPERA_PLANO:
            return None
        reloj.sleep(0.5)


def _nombre(elemento):
    nombres = elemento.get("name") or {}
    return str(nombres.get("es") or next(iter(nombres.values()), "")).strip()


SEPARADOR = " - sector "


def bloque_de(localidad):
    """ "TERCER PISO (305-315) - sector 308" -> "TERCER PISO (305-315)", como lo llama la tabla."""
    return localidad.rsplit(SEPARADOR, 1)[0]


def pide(pedido, categoria, sector):
    """
    Si `pedido` nombra ese sector:
      "306"      -> solo el 306, aunque el bloque se llame "TERCER PISO (305-315)"
      "305-315"  -> cualquier sector de ese rango
      "PLATEA"   -> todos los sectores de los bloques cuyo nombre contenga la palabra
    """
    texto, sector = _normalizar(pedido), _normalizar(sector)
    rango = re.fullmatch(r"(\d+) (\d+)", texto)
    if rango:
        return sector.isdigit() and int(rango.group(1)) <= int(sector) <= int(rango.group(2))
    if texto.isdigit():
        return sector == texto
    return bool(texto) and (texto in _normalizar(categoria) or texto in sector)


def boletas_por_sector(datos, pedidos):
    """
    ({localidad: boletas}, [pedidos sin ninguna boleta]). La localidad se llama "BLOQUE - sector 306",
    o solo "PLATEA" si el sector es el bloque entero. Una cantidad que no sea un numero queda en None:
    hay boletas, pero no se sabe cuantas.
    """
    cantidades, encontrados = {}, set()
    for bloque in datos.get("priceRangeCategories") or []:
        categoria = _nombre(bloque)
        disponibilidad = bloque.get("areaBlocksAvailability") or {}
        for elemento in (bloque.get("blocks") or []) + (bloque.get("areas") or []):
            valor = (disponibilidad.get(str(elemento.get("id"))) or {}).get("availability", 0)
            if not valor:
                continue
            sector = _nombre(elemento)
            for pedido in pedidos:
                if pide(pedido, categoria, sector):
                    igual = _normalizar(sector) == _normalizar(categoria)
                    nombre = categoria if igual or not sector else f"{categoria}{SEPARADOR}{sector}"
                    cantidades[nombre] = valor if isinstance(valor, int) else None
                    encontrados.add(pedido)
    return cantidades, [p for p in pedidos if p not in encontrados]
