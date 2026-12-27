# microbit-projects-tools

Programas de ordenador que acompañan a las instrucciones de
[microbit-projects](https://github.com/cenieto/microbit-projects) (la estación meteorológica). Hoy hay uno: `estacion-thingspeak`, que sube a ThingSpeak las medidas de un fichero de datos (una línea por intervalo) o las que la micro:bit escribe por USB, y mide el consumo de datos.

## Quién lo usa

Niños de unos 11 años, con un adulto, en **Windows**, siguiendo las etapas de microbit-projects. Por eso:

- Todo lo que ve el usuario va **en español**, en frases cortas y sin jerga. Los errores dicen qué revisar ("Revisa la clave de escritura"), no la excepción.
- Docstrings, comentarios, nombres y logs van **en inglés**. Los textos de usuario salen de `messages.py`, `upload.py` (errores de `UploadSettingsError`), `gui.py` y `cli.py`.
- Si cambias algo que el usuario ve (textos de la ventana, mensajes, valores por defecto, campos), revisa también las páginas de microbit-projects que lo describen: `etapa-0-thingspeak.md` y `etapa-1-simulador.md` citan textos exactos de la ventana.

## Estilo del código (legibilidad para una persona)

Se aplica a todo el código nuevo y al que se toque:

- **Controles de flujo sin expresiones**: un `if`, `elif` o `while` solo lleva una variable `bool` (o su negación). La comparación o la combinación (`and`, `or`, `is None`, `isinstance`, `in`, `==`, `<`...) se evalúa antes y se guarda en una variable con nombre que diga qué significa: `is_interval_too_short = seconds < MINIMUM_INTERVAL_S` y después `if is_interval_too_short:`. Una condición de una sola variable o llamada sin argumentos (`if self.run:`) vale tal cual. Si mypy necesita el `isinstance` para saber el tipo, se usa `cast(...)` dentro del bloque.
- **Nombres verbosos**: toda variable, argumento y función dice qué es o qué hace (`user_email_address`, no `ue`; `calculate_total_price_with_tax`, no `calc`). Nada de `x`, `tmp`, `res`, `val`. Quedan fuera los nombres que impone otra interfaz (métodos de `httpcore`, `argparse`, `logging`, campos de pydantic como `key`/`id`, los métodos abstractos `get`/`send`/`transform` de los *readers*, *senders* y *transformers*).
- **Funciones pequeñas**: una función hace una cosa. Si tiene lógica compleja, se saca una parte a otra función con nombre propio (por ejemplo `verify_line_of_data_file` y `verify_key_and_value_of_data_file`, en vez de un solo `verify_data_file` con bucles anidados). Como guía, el cuerpo cabe en unas 15 líneas y no anida más de dos niveles.
- **Excepción conocida**: el `if sys.platform == "win32":` de `roby/line_chunkers/line_file_chunkers/locked_file.py` se queda con la comparación dentro, porque mypy la necesita para entender la plataforma. Las funciones que solo montan interfaces de tkinter o parsers de `argparse` pueden pasar de 15 líneas si son una lista de widgets o de argumentos.

## Comandos

Local, con Docker (`./stack`): `./stack build`, `./stack up`, `./stack test`, `./stack ruff`, `./stack format`, `./stack mypy packages`.

Sin Docker (por ejemplo, en Claude Code en la web), con uv:

```bash
uv sync
uv run pytest
uv run ruff check --fix && uv run ruff format
uv run mypy packages
```

Antes de dar un cambio por bueno: pytest, ruff y mypy sin errores.

## Estructura

Dos paquetes en `packages/`: `roby` (la biblioteca genérica: lectores, parsers, chunkers, tubería, ThingSpeak, puerto de la micro:bit, todo menos la CLI) y `microbit-tools` (`cli.py`, la línea de órdenes, y `gui.py`, la ventana; ambos usan `roby`). Las rutas de esta sección son relativas a `packages/roby/src/roby/`, salvo `cli.py`, que está en `packages/microbit-tools/src/microbit_projects_tools/`. Las pruebas están en `packages/roby/tests/` y `packages/microbit-tools/tests/`.

Una tubería (`pipeline.DataPipeline`) que, una vez por intervalo, pide datos a un *reader*, los pasa por *transformers* y los da a cada *sender*. Cada pieza tiene una clase de configuración de pydantic (`...Config`) registrada en `builder.py` y en las uniones discriminadas de `readers/sequence.py` y `settings.py`; una pieza nueva va en los tres sitios.

- **Formato de la línea**: la clave de cada medida es `fieldN`, el número del campo de ThingSpeak, igual en todas las etapas. Los lectores de JSON (`json_file.py`, `json_log.py`, `serial_port.py`) no tienen configuración de medidas ni unidades. La ventana y la línea de órdenes no ponen `data_configs`. `ThingSpeakSender` sube al campo de su nombre cada `Data` con clave `field1`..`field8` y se salta las demás. No hay mapeo de campos ni nombres de medidas en ningún sitio (ni en la ventana). Field 1 es la hora de la medición y viene en la línea (`field1`, la genera MakeCode; timestamp Unix en segundos (UTC) con la hora real), no la añade el programa.
- **Hora para la micro:bit**: `SerialPortReader` escribe en el puerto `hora:1798101720` (timestamp Unix en segundos, UTC) al abrirlo y cada `SECONDS_BETWEEN_CLOCK_MESSAGES`. La lee el bloque **hora real** de la extensión `hora-real` (repositorio `microbit-projects-extensions`): el prefijo `hora:` está en los dos sitios. La línea sigue siendo corta a propósito: el buffer de recepción de la micro:bit es pequeño. El `field1` lo sigue escribiendo la micro:bit.
- **Modelo de datos** (`models/data.py`): `DataInfo` (`key`, y `dtype` y `units` opcionales) → `DataBase` (añade `id`; inmutable) → `DataString`, `DataFloat`, `DataInteger` y `DataError`. `build_data_or_report_error(data_info, valor)` crea el `Data` con `data_adapter.validate_python`: usa el `dtype` si lo hay y, si no, el tipo del valor (entero, decimal o texto). Un valor no válido (`true`, `null`, una lista, `NaN`, un texto para un `float`...) sale como `DataError` con su clave.
- **Carpetas de los lectores**: lo que usan varios lectores va en la carpeta más baja que los contiene a todos.
  - `readers/`: `abcs.py` (`ReaderAbstract` y su configuración), `sequence.py`, `simulated.py`, `timestamp.py`.
  - `readers/line_readers/`: `abcs.py` (`LineReaderBase`, `ParsedLine`), `data_configs.py` (`DataInfoList`, que comparten el USB y los ficheros JSON), `serial_port.py`.
  - `readers/line_readers/line_file_readers/`: `abcs.py` (`LineFileReaderBase` y su configuración), `data_configs.py` (`TextFileDataInfo` y `TextFileDataInfoList`, para los lectores de texto).
    - `file/`, ficheros ya terminados (`FileLineChunker`): `abcs.py` (`FinishedFileReaderBase`), `json_file.py`, `single_value_text_file.py`, `comma_separated_text_file.py`.
    - `log/`, ficheros en los que otro programa sigue escribiendo (`LogLineChunker`): `abcs.py` (`LogFileReaderBase`), `json_log.py`, `single_value_log_file.py`, `comma_separated_log_file.py`.
    - La base de cada carpeta pone el *chunker*; cada lector solo tiene su configuración y su *parser*.
  - Las pruebas siguen las mismas carpetas en `packages/roby/tests/readers/`. Como `tests/` no tiene `__init__.py`, dos ficheros de pruebas no pueden llamarse igual.
- **Bases de los lectores** (`readers/abcs.py`): una sola clase abstracta, `ReaderAbstract`, con `get()`, que devuelve una lista de `Data`. `SimulatedReader` y `TimestampReader` heredan de ella; los de ficheros, de `LineReaderBase`. `SerialPortReader` hereda directamente de `ReaderAbstract`: tiene su *chunker* y su *parser* como atributos, porque no devuelve todas las líneas, solo la última.
- **Configuración de los datos**: cada configuración declara su campo. Los lectores de un solo dato (texto, hora, simulados) tienen `data_config`: una subclase de `DataInfo` que limita el `dtype` (`SimulatedDataInfo`, `TimestampDataInfo`) u obliga a darlo (`TextFileDataInfo`). En los simulados, un `data_config` del YAML sustituye entero al de por defecto: hay que poner también las `units`. Los de JSON (fichero, log, USB) tienen `data_configs`: una `DataInfoList` (`readers/line_readers/data_configs.py`; no vacía y sin claves repetidas), o `None`. Los de valores separados por comas tienen `data_configs` obligatorio: una `TextFileDataInfoList`, con el `dtype` de cada valor y en el orden de la línea.
- `upload.py`: monta la tubería de subida y valida lo que escribe el usuario y el fichero de datos (`verify_data_file`). La usan la ventana y la línea de órdenes.
- `gui.py` (en `microbit-tools`): la ventana de tkinter (`estacion-thingspeak.exe`), con las pestañas *Fichero* y *USB*. **No sube nada: ejecuta la línea de órdenes** con `cli_runner.py` (otro proceso) y enseña lo que escribe por salida estándar (normal) y de errores (en rojo). La clave va por la variable de entorno, no por los argumentos. No tiene pruebas automáticas: la lógica que se pueda probar va en `upload.py`, `messages.py` o `cli_runner.py`, que no importan tkinter.
- `traffic.py`: `CountingTransport` cuenta los bytes en el socket TCP, por debajo de TLS, así que incluye el *handshake*; cada envío abre su conexión. `ThingSpeakSender` lo usa si se le da un `TrafficMeter`. Usa atributos privados de `httpcore` (`AnyIOStream._stream`): si se sube `httpx`, `tests/test_traffic.py` lo avisa.
- `ports.py`: busca el puerto de la micro:bit (identificadores USB 0D28:0204) para la pestaña USB y la orden `puertos`.
- `cli_runner.py`: ejecuta la línea de órdenes para la ventana. En Windows `stop()` usa `taskkill /T` porque el `.exe` de la línea de órdenes arranca un segundo proceso, y espera pocos segundos a las últimas líneas para no dejar la ventana bloqueada.
- `messages.py`: traduce errores y logs a mensajes para la ventana.
- `cli.py`: línea de órdenes (`estacion-thingspeak fichero ...`, `log ...` y `usb ...`). `fichero` termina solo al acabar el fichero (`run_until_stopped_or_end_of_file`); `log` y `usb` siguen hasta Ctrl+C. Si el fichero falla a mitad, lo dice y sale con 1. Va dentro del `.exe` de la ventana como `estacion-thingspeak-cli.exe`.
- **Lectores de líneas**: un lector es la suma de dos piezas, que se juntan en `LineReaderBase` (`readers/line_readers/abcs.py`) para los ficheros y en `SerialPortReader` para el USB. Solo se aceptan formatos con un dato completo por línea; no se leen documentos JSON con listas `[...]`.
  - **Chunker** (`line_chunkers/`, base `LineChunkerBase`): `get_lines()` lee un trozo de la fuente y devuelve sus líneas completas; una lista vacía es "no hay más ahora". Sabe abrir, bloquear y recordar la posición; no sabe qué significan las líneas.
    - `FileLineChunker`: fichero ya terminado. Lo deja abierto y bloqueado hasta `close()` (`locked_file.py`: en Windows lo impone el sistema; en Linux `flock` solo lo respetan los programas que lo piden). La última línea también tiene que acabar en `\n`: si no, `UnfinishedLastLineError`.
    - `LogLineChunker`: fichero en el que otros programas añaden líneas. Lo abre y lo cierra en cada lectura. Antes de leer comprueba que la última línea entregada sigue en su sitio; si no, `LogModifiedError`. Una línea sin `\n` se deja para después.
    - `SerialLineChunker`: el puerto de la micro:bit, que sigue abierto.
  - **Parser** (`line_parsers/`, base `LineParserBase`): `parse_line()` convierte el texto de una línea en una lista de `Data` o lanza `LineFormatError`. `SingleValueLineParser` recibe un `DataInfo` y la línea entera es el valor. `CommaSeparatedLineParser` separa la línea por comas (sin comillas: un valor no puede llevar una coma) y lanza `LineFormatError` si no hay tantos valores como `data_configs`. `JsonLineParser` acepta un objeto JSON y nada más (nada de tolerar comillas dobles repetidas, comas ni texto alrededor) y recibe `data_configs`: con `None` hace un `Data` por clave, sea cual sea; con una lista, el objeto debe tener exactamente esas claves, en cualquier orden, y cada `Data` lleva el `dtype` y las `units` de su configuración.
  - `LineReaderBase` devuelve una línea por `get()`, salta las vacías y pone el número de línea en el error. `LineFileReaderBase` añade `verify_format_before_sending` (por defecto `True`: recorre el fichero entero antes de devolver la primera línea; solo está en la configuración, no en la ventana). El fichero nunca se guarda en memoria, solo las líneas de un trozo.
  - Lectores: `JsonFileReader` (fichero + JSON), `JsonLogReader` (log + JSON), `SingleValueTextFileReader` (fichero + valor), `SingleValueLogFileReader` (log + valor), `CommaSeparatedTextFileReader` (fichero + comas), `CommaSeparatedLogFileReader` (log + comas) y `SerialPortReader` (puerto + JSON; se queda con la última línea buena y salta las rotas). Los errores están en `line_errors.py` y `messages.describe_file_error` los pasa al español.
  - **El lector lo decide la pestaña de la ventana o la orden, no el contenido del fichero**: *Fichero* usa `json_file` (orden `fichero`, que termina al acabar el fichero) y *USB* el puerto (orden `usb`). `json_log` (orden `log`, que espera líneas nuevas hasta Ctrl+C) solo está en la línea de órdenes, sin pestaña: se guarda para el futuro. `DataFileKind` y `COMMAND_NAME_OF_FILE_KIND` están en `upload.py`.
  - La línea de órdenes crea el lector con `verify_format_before_sending=False` y lo comprueba con `verify_data_file_reader`, que además mira los campos y los números, para no recorrer el fichero dos veces y enviar lo mismo que se ha comprobado. La ventana usa `verify_data_file`, que cierra el fichero al terminar.
- `main.py` + `settings.py` + `config.example.yaml`: la tubería montada desde YAML, para desarrollo.

## Windows y el `.exe`

- El código tiene que funcionar en Windows: nada de módulos solo de Unix sin alternativa (ver `roby/line_chunkers/line_file_chunkers/locked_file.py`; `uv run mypy --platform win32 packages` revisa los tipos de la parte de Windows).
- `windows/build.ps1` construye con PyInstaller `dist/estacion-thingspeak-cli.exe` (con consola) y `dist/estacion-thingspeak.exe` (la ventana, sin consola, con el anterior dentro). Solo funciona en Windows.
- En Linux no se puede construir. El workflow `.github/workflows/windows-exe.yaml` se dispara **al publicar una release**: guarda los programas como artefacto (`estacion-thingspeak`) y los adjunta a la release. Las instrucciones de microbit-projects enlazan a las releases para descargarlo.

## Límites de ThingSpeak

La cuenta gratuita admite una subida cada 15 s y tira las más rápidas sin avisar: `MINIMUM_INTERVAL_S = 15`, 20 por defecto. Una respuesta `0` significa que no guardó la entrada (`ThingSpeakError`), normalmente por una clave mal puesta.
