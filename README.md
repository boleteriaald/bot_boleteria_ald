# Monitor de disponibilidad de boletas

Monitor automatizado que revisa en bucle una lista de URLs de venta y reventa de
boletas, detecta cuándo aparecen localidades disponibles y avisa por **Telegram**.

> **Estado:** prototipo funcional en refactorización. Ver
> [Limitaciones conocidas](#limitaciones-conocidas) antes de confiar en él a ciegas.

---

## Qué hace

- Revisa en bucle infinito las URLs definidas en `URLS_A_MONITOREAR`.
- Detecta la plataforma de cada URL y aplica el método de lectura que le corresponde.
- Filtra las localidades encontradas por palabras clave, definidas por URL en
  `FILTROS_LOCALIDADES` (por ejemplo, avisar solo de `TRIBUNA` y `PLATEA`).
- Envía un mensaje de Telegram cuando hay disponibilidad que coincide con el filtro.
- Te avisa también si una boletera responde con una verificación anti-bot (el
  monitor no puede leer ese sitio mientras dure) o con una sala de espera (la venta
  abrió y hay fila).
- Si Comet se cierra o se cae, **lo vuelve a abrir solo** (con el mismo perfil, así
  que conserva tus sesiones) y te avisa con un único mensaje: "lo relancé". Tarda unos
  segundos. Si no consigue recuperarlo, te avisa de que el monitor está **ciego** y
  sigue intentándolo: reconexión cada 30 s, relanzamiento como mucho cada 5 min. Si
  solo se perdió la conexión y Comet seguía abierto, reconecta sin molestarte.
  Mientras tanto no visita ninguna boletera: los intentos son contra el propio Comet.
- Se conecta a una ventana de Comet **que ya tienes abierta y con sesión iniciada**,
  en lugar de abrir un navegador nuevo. Esto reutiliza tus cookies y reduce mucho la
  probabilidad de que las plataformas detecten la automatización.

## Qué NO hace

- **No paga nunca.** Por defecto solo observa y avisa. Solo en Ticketmaster, y solo
  para las URLs que actives en `RESERVAR_TICKETMASTER`, el bot además **reserva**
  (hasta 4 boletas, bajando a 3, 2 o 1 si no hay tantas) en una pestaña nueva y te
  avisa por Telegram; se detiene en "Selecciona cómo deseas abonar" y el pago lo
  haces tú dentro de los ~5 minutos que dura la reserva. Nunca acepta la Garantía
  Extendida y siempre elige "Boleto Digital en la App". Ver `reserva_ticketmaster.py`.
  Reserva en un navegador aparte (Comet, `iniciar_comet_debug.bat`, puerto 9223) con
  su propia sesión de Ticketmaster; ver `RESERVA_PUERTO_DEPURACION`.
  En el resto de plataformas la compra es a mano, en **otra pestaña**: la pestaña del
  bot cambia de página en cada consulta y te la quitaría de las manos.
- No inicia sesión por ti. Debes estar logueado previamente en el perfil de Comet
  que usa el monitor.
- No envía WhatsApp. Ese canal existió (vía CallMeBot) y se retiró; el único canal
  de notificación es Telegram.

## Plataformas soportadas

| URL                                                               | Qué revisa                                                                                                               |
|-------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| `*.checkout.tuboleta.com` (tuboletapass, breakfast, tbpgpal, ...) | Filas de localidades que no estén marcadas como "Agotado"                                                                |
| `pasala.checkout.tuboleta.com` (reventa)                          | Casillas de categoría (`seat-cat-checkbox`) que aparezcan activas                                                        |
| `www.ticketmaster.co`                                             | Catálogo de sectores que publica la propia página, con los disponibles y los agotados. No necesita pulsar "Ver entradas" |
| `www.taquillalive.com/performance-details`                        | Presencia del botón "Compra Tus Tiquetes"                                                                                |
| `www.taquillalive.com/book-performance`                           | Sectores listados en el panel de compra                                                                                  |

## Requisitos

- Python 3.10 o superior (probado con 3.12)
- Comet instalado
- Un bot de Telegram propio (lo creas con [@BotFather](https://t.me/BotFather))
- Cuenta ya registrada en las plataformas que vayas a monitorear

## Instalación

```bash
git clone https://github.com/boleteriaald/bot_boleteria_ald.git
cd bot_boleteria_ald
python -m venv .venv
source .venv/Scripts/activate    # Git Bash en Windows
pip install -r requirements.txt
```

## Configuración

### 1. Credenciales

Crea un archivo `config.py` en la raíz del proyecto con dos valores:

```python
TELEGRAM_BOT_TOKEN = "el token que te entrega @BotFather"
TELEGRAM_CHAT_ID = "tu ID de usuario, que te da @userinfobot"
```

Escríbele al menos una vez a tu bot desde Telegram antes de usarlo; si no, no puede
enviarte mensajes.

Los botones para elegir qué reservar (ver "Elegir desde Telegram") están **activos por
defecto**. En todo PC que **no** sea el que corre el monitor 24/7, apágalos:

```python
ESCUCHAR_TELEGRAM = False
```

### 2. URLs a monitorear

Se editan directamente en el script, en la lista `URLS_A_MONITOREAR`:

```python
URLS_A_MONITOREAR = [
    "https://www.ticketmaster.co/event/nombre-del-evento",
    "https://breakfast.checkout.tuboleta.com/selection/event/seat?perfId=...",
]
```

### 3. Filtros por localidad

En el diccionario `FILTROS_LOCALIDADES`, la clave es la URL y el valor es la lista de
palabras clave que te interesan:

```python
FILTROS_LOCALIDADES = {
    "https://...la-misma-url-exacta...": ["TRIBUNA", "PLATEA", "307"],
}
```

Reglas del filtro:

- La coincidencia es **parcial**: `"platea"` encuentra `"PLATEA ORIENTAL 2"`.
- Se ignoran mayúsculas, tildes, espacios repetidos y separadores (`-`, `,`, `/`):
  `"PLATEA E PARES"` encuentra `"Platea E  Pares"`, y `"110, 112"` encuentra
  `"110 - 112 - 114"`. Los nombres los escribe a mano cada boletera y no son
  consistentes, así que esto evita fallos silenciosos.
- Usa la palabra más corta que identifique la localidad (`PLATEA A`, `PREFERENCIAL`,
  `119`). No copies el nombre completo de la página informativa del evento: en la
  de venta suele cambiar (los rangos se parten, se añaden sufijos de edad).
- Ojo con los nombres contenidos en otros: `NORTE BAJA` también encuentra
  `ORIENTAL NORTE BAJA`. Y con los números cortos: `11` encuentra `110`, `111`…
- La URL debe ser **idéntica** a la de `URLS_A_MONITOREAR`, carácter por carácter.
  Si no coincide, el filtro se ignora en silencio.
- Una URL **sin** filtro definido notifica **cualquier** disponibilidad.

**Mínimo de boletas.** Una localidad con menos de `MINIMO_BOLETAS` (2) no se avisa ni se
reserva sola; al llegar a 2 avisa como nueva. Para otro mínimo en un evento:

```python
MINIMO_POR_URL = {
    "https://...la-misma-url-exacta...": 4,     # 1 = avisar también de las sueltas
}
```

Solo actúa donde la página dice la cantidad: Tuboleta "Mejor sitio" y Ticketmaster. En el resto
avisa como siempre. No distingue si los asientos están juntos, y los palcos no se descartan
porque se venden enteros.

**Un sector concreto (Tuboleta).** `FILTROS_LOCALIDADES` compara con el nombre del bloque, así que
`305` avisa de todo "TERCER PISO (305-315)" y `306` no encuentra nada. Para vigilar sectores:

```python
SECTORES_TUBOLETA = {
    "https://...seat?perfId=...&table=1&productId=...": ["306"],        # solo el 306
    # ["305-315"]  -> cualquiera del rango que tenga él solo el mínimo de boletas
    # ["206", "PLATEA"]  -> el 206 o la platea
}
```

Solo para URLs "Mejor sitio" (`seat?perfId=…`). En ellas se ignoran `FILTROS_LOCALIDADES` y
`EXCLUIR_LOCALIDADES`, y los avisos no llevan botones. Si la URL está también en `RESERVAR_TUBOLETA`,
el bot añade al carrito boletas del **bloque** donde vio el sector: Tuboleta elige los asientos, que
pueden ser de otro sector del mismo bloque. Por eso allí van nombres de bloque (`"TERCER PISO"`).

## Uso

**Paso 1** — Lanza el monitor. Si Comet no está abierto en modo debug, lo abre él
mismo (una ventana aparte, con un perfil propio en `C:\selenium\CometMonitorProfile`):

```bash
python "main13_filters_all_urls lina.py"
```

**Paso 2** — La primera vez, inicia sesión en esa ventana de Comet en las
plataformas que vayas a monitorear. El perfil la conserva mientras la plataforma no la caduque.

`iniciar_comet_monitor.bat` sirve si prefieres abrir Comet a mano antes.

El script imprime el progreso en consola y no se detiene solo: córtalo con `Ctrl+C`.
Si cierras la ventana de Comet con el monitor en marcha, la volverá a abrir: para
parar de verdad, detén primero el monitor.

### Actualización automática desde GitHub

En el PC que corre el monitor 24/7, lánzalo así en lugar de con `python …`:

```bash
iniciar_monitor_autoactualizable.bat
```

Por defecto corre `monitor_todas_las_urls.py` (para otro script, pásalo como argumento).
`actualizador.py` arranca el monitor y cada minuto hace `git fetch` contra GitHub. Cuando hay
commits nuevos en `main`:

1. Comprueba que se pueden aplicar: rama `main`, sin cambios sin commitear en ese PC y que
   todos los `.py` que cambian compilan. Si algo falla, avisa por Telegram (una vez por
   commit) y **sigue con la versión que ya corría**.
2. Pide al monitor que se detenga **antes de la siguiente URL**: nunca corta una lectura ni
   una reserva. Comet no se cierra.
3. Hace `git pull` (solo avance directo), relanza el monitor y avisa por Telegram:
   "🔄 Monitor actualizado a …".

Además, si el monitor se cae solo, lo relanza al minuto y manda por Telegram los últimos
errores que escribió (como mucho un aviso cada 30 min). Si no queda ninguna URL activa, se
detiene y vuelve a arrancar solo con el siguiente commit.

Reglas para que funcione:

- En ese PC **no se edita a mano**: todo cambio llega por commit. Un archivo modificado ahí
  bloquea las actualizaciones (te llega el aviso con el nombre del archivo).
- `config.py` y `estado_notificaciones.json` no están en git: el pull no los toca.
- Al reiniciar se pierde lo que el monitor solo tiene en memoria: el enfriamiento de 10 min
  de las reservas, la cuenta de entradas de `"completar"` y la pestaña de Eleventickets que
  esperaba a que pasaras Cloudflare. Los avisos y las reservas ya vistas sí se conservan.
- Si un commit cambia el propio `.bat`, ciérralo y ábrelo de nuevo a mano. Si cambia
  `actualizador.py`, se relanza solo.
- Registro en `logs/actualizador.log`. Para que arranque con Windows, pon un acceso directo
  al `.bat` en la carpeta que abre `Win+R` → `shell:startup`.

### Elegir desde Telegram qué reservar

Salvo con `ESCUCHAR_TELEGRAM = False` en `config.py`, cada aviso de disponibilidad de **Ticketmaster**
o de **Tuboleta** (página "Mejor sitio", `selection/event/seat`) trae un botón por localidad:

1. Tocas la localidad → el bot pregunta cuántas boletas (1-4 en Ticketmaster; 1-10 en Tuboleta).
2. Tocas la cantidad → queda en cola ("⏳ Reservaré…").
3. Antes de la siguiente URL, el monitor la reserva en el Comet de reserva hasta la pantalla de
   pago, igual que la reserva automática, y te manda el resultado.
4. **Pagas tú** desde el escritorio remoto (abajo). El bot nunca paga ni toca medios de pago.

- Los botones valen 30 min y se pierden si el monitor se reinicia: usa el del aviso más reciente.
- Solo responde a tu chat (`TELEGRAM_CHAT_ID`).
- Telegram entrega cada toque a un solo PC: si dos PC escuchan el mismo bot, se pisan (error 409
  en el registro). Deja escuchando solo el de casa: en los demás, `ESCUCHAR_TELEGRAM = False`.
- Es independiente de la reserva automática (`RESERVAR_TICKETMASTER`, `RESERVAR_TUBOLETA`), que
  sigue igual.

### Pagar desde el celular: escritorio remoto

Para pagar la reserva (o resolver un "no eres un robot") sin estar frente al PC de casa, con
**Escritorio remoto de Chrome** (gratis):

1. En el PC de casa, abre `https://remotedesktop.google.com/access` (sirve Comet), entra con tu
   cuenta de Google, pulsa **Configurar acceso remoto**, instala lo que descarga, ponle nombre al
   equipo y un **PIN de al menos 6 dígitos**.
2. En el celular, instala la app **Chrome Remote Desktop**, entra con la misma cuenta y toca el
   equipo. Pide el PIN.
3. Al llegar el "RESERVA LISTA - ENTRA A PAGAR", conéctate: la pestaña de pago está en el
   **Comet de reserva** (puerto 9223). No toques el Comet del monitor ni su pestaña.

- Activa la verificación en dos pasos de esa cuenta de Google: da acceso a tu PC.
- El PC no debe suspenderse (Configuración → Sistema → Energía: "Nunca").
- En el celular: pellizca para hacer zoom y usa el icono de teclado para escribir.

### Otro equipo o Linux (VPS) y modo prueba

Sin tocar el script, `config.py` de cada equipo puede cambiar el navegador, el perfil del
monitor y el chromedriver. Sin estas líneas todo queda como en Windows con Comet:

```python
NAVEGADOR = "/usr/bin/chromium"            # ejecutable del navegador del monitor
PERFIL_MONITOR = "/home/ubuntu/perfiles/monitor"
CHROMEDRIVER = "/usr/bin/chromedriver"     # en Linux ARM es obligatorio: no hay driver que bajar
MODO_PRUEBA = True
```

Con `MODO_PRUEBA = True` el monitor lee las mismas páginas al mismo ritmo y lo apunta todo en
`logs/monitor.log` (cada aviso como `MODO_PRUEBA: aviso no enviado | …`), pero **no manda
Telegram, no reserva y no escucha botones**; el actualizador tampoco avisa. Sirve para probar un
equipo nuevo (p. ej. si la IP de un VPS sale bloqueada) mientras el PC de casa sigue avisando.
La única excepción son los avisos de verificación de Tuboleta (ver abajo): sin la persona no se
resuelven, así que salen también en modo prueba, si `config.py` tiene el token real.

### Cuando Tuboleta pide "verifica que no eres un robot"

Tuboleta usa DataDome. Si al leer una página sale su verificación, el monitor:

1. **Deja de visitar Tuboleta** (todas sus páginas, Pásala incluida) para no empeorarlo. Lo demás
   se sigue vigilando en otra pestaña.
2. Deja la verificación **quieta en su pestaña** del navegador del monitor y te avisa por Telegram
   ("🧩 TUBOLETA PIDE VERIFICAR…"), con un recordatorio cada 30 minutos.
3. **Tú la resuelves** en esa pestaña, por escritorio remoto o VNC. El bot nunca intenta resolverla.
4. En cuanto desaparece, cierra esa pestaña, avisa "✅ … Retomo la vigilancia" y vuelve a Tuboleta.

Si en vez del rompecabezas sale "Access is temporarily restricted" (bloqueo duro), no hay nada que
resolver: se levanta solo con el tiempo. El monitor avisa una vez ("⛔ TUBOLETA BLOQUEÓ…") y hace
una sola carga de prueba cada 3 horas. Antes de este cambio el captcha se leía como "lectura
vacía" y la página se recargaba en cada ronda; en el VPS de prueba eso terminó en bloqueo duro.

Al quitar el modo prueba, borra antes el `estado_notificaciones.json` de ese equipo: las
localidades vistas durante la prueba cuentan como ya avisadas y ya intentadas.

## Pruebas

Las pruebas viven en `tests/` y usan `unittest`, que viene con Python. No leen tu
`config.py`, no envían nada por Telegram, no visitan boleteras y no tocan tu estado
ni tu registro: todo va a carpetas temporales.

```bash
python -m unittest discover -s tests -v
```

Hay dos pruebas contra el Comet real, desactivadas por defecto. Necesitan el monitor
**detenido**, porque comparten la ventana de Comet:

```bash
set MONITOR_PRUEBAS_CHROME=1
python -m unittest discover -s tests -p "test_chrome_real.py" -v
```

Con `MONITOR_PRUEBAS_RELANZAR=1` se activa además la que **cierra** el Comet del
monitor para comprobar que se relanza solo. Solo toca el Comet del perfil del
monitor, nunca tu navegador normal.

Que los avisos **lleguen de verdad** a tu Telegram no lo comprueban las pruebas de
`tests/`, que usan un doble. Para eso está `probar_telegram.py`, que envía mensajes
reales con tu bot:

```bash
python probar_telegram.py
```

Sin argumentos envía un aviso de disponibilidad de ejemplo; con `todos`, también los
de Comet relanzado y de bloqueo. Van marcados como prueba. No abre Comet ni visita
boleteras.

## Cómo funciona por dentro

```
iniciar_comet_monitor.bat
        │  abre Comet con --remote-debugging-port=9224
        ▼
conectar_chrome()  ──► Selenium se ancla a esa ventana (no abre una nueva)
        │
        ▼
monitorear_urls()  ──► bucle infinito
        │
        ├─ para cada URL: detecta la plataforma y la lee
        │        (contar_localidades_disponibles / contar_articulos_pasala /
        │         verificar_disponibilidad_ticketmaster / ..._taquillalive_*)
        │
        ├─ filtrar_localidades()  ──► aplica las palabras clave de esa URL
        │
        └─ si queda algo: enviar_telegram()
```

## Notificaciones: cuándo avisa y cuándo calla

El monitor recuerda de qué ya te avisó, así que **no repite el mismo mensaje en cada
vuelta del bucle**. Una localidad genera aviso cuando:

1. **Aparece por primera vez** — la transición de agotado a disponible, que es lo que
   de verdad importa.
2. **Sigue disponible y han pasado 10 minutos** desde el último aviso. Es un
   recordatorio, marcado como tal en el mensaje, por si no viste el primero.

El registro es **por localidad individual**, no por URL: si ya te avisó de `PLATEA 307`
y luego aparece `TRIBUNA 202`, la segunda también genera aviso.

**Tolerancia a lecturas fallidas.** Si una página carga lenta, la lectura puede salir
vacía aunque las boletas sigan ahí. Para que ese parpadeo no dispare un aviso nuevo al
ciclo siguiente, una localidad no se da por agotada hasta **tres lecturas consecutivas**
sin verla.

**Si Telegram falla**, el aviso no se da por enviado: se reintenta en la ronda
siguiente en lugar de esperar al recordatorio de 10 minutos. Lo mismo con los avisos
de bloqueo. En el registro queda como `AVISO NO ENVIADO, se reintentara`.

El estado vive en `estado_notificaciones.json` (excluido de git) y sobrevive a los
reinicios: si cortas el script y lo relanzas, no te bombardea con lo que ya sabías.

Para ajustar el comportamiento, en la cabecera del script:

```python
INTERVALO_RECORDATORIO = 600  # Segundos entre recordatorios
LECTURAS_VACIAS_PARA_OLVIDAR = 3  # Lecturas en vacío antes de dar algo por agotado
```

Si quieres empezar de cero (por ejemplo, para forzar que te vuelva a avisar de todo),
basta con borrar el archivo de estado:

```bash
rm estado_notificaciones.json
```

## Registro de lo que hace

Además de la consola, el monitor escribe en `logs/monitor.log` (excluido de git):

- una línea por ronda y otra por URL, con cuántas localidades leyó disponibles,
  agotadas y filtradas;
- cada aviso enviado y, sobre todo, **los que no se pudieron enviar**;
- bloqueos anti-bot, salas de espera y cargas de página que se agotaron;
- cada error, con su traza completa.

El archivo rota al llegar a 5 MB y conserva los 5 anteriores (unos 25 MB en total,
alrededor de una semana de funcionamiento continuo).

La marca que conviene vigilar es `LECTURA VACIA`: la URL no devolvió ni disponibles
ni agotadas. Puede ser un evento sin nada que mostrar, pero si una URL la repite
ronda tras ronda, lo normal es que su lectura se haya roto.

Para verlo en vivo desde PowerShell:

```powershell
Get-Content logs\monitor.log -Tail 40 -Wait
```

Y para quedarte solo con lo importante:

```powershell
Select-String -Path logs\monitor.log -Pattern "ERROR|WARNING|AVISO|LECTURA VACIA"
```

## Limitaciones conocidas

Documentadas a propósito, para que no sorprendan:

- **Ticketmaster con sala de espera.** Si un evento abre con cola virtual, el bot te
  avisa de que la venta abrió, pero no puede decirte qué localidades hay hasta que
  pase la cola.
- **Ticketmaster puede cambiar su estructura interna.** El detalle por localidad
  depende de cómo organiza los datos de su página. Si lo cambia, el bot pasa a un
  modo sin detalle: avisa "venta abierta [SIN DETALLE]" saltándose los filtros, en
  vez de quedarse callado.
- **Falsos positivos.** La lectura de Tuboleta y TaquillaLive se apoya en selectores
  genéricos (`div` con clase `row`) y en la ausencia de la palabra "Agotado". Puede
  contar como localidad algo que no lo es.
- **Configuración a mano.** `URLS_A_MONITOREAR` y `FILTROS_LOCALIDADES` son dos listas
  separadas dentro del código; es fácil que se desincronicen.

## Seguridad

- `config.py` **nunca** debe subirse al repositorio. Ya está en `.gitignore`; revisa
  con `git status` antes de cada commit.
- Este es un repositorio **público**: una credencial subida por error queda indexada
  y es recogida por bots en minutos. Si pasa, rota el token de inmediato.
- El monitor no necesita —ni usa— las contraseñas de las plataformas: la sesión vive
  en el perfil de Comet.

## Aviso

Herramienta de uso personal. Automatizar la consulta de estos sitios puede ir en
contra de sus términos de servicio; úsala con moderación y bajo tu responsabilidad.
