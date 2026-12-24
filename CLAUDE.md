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
- **Excepción conocida**: el `if sys.platform != "win32": import fcntl` de `readers/text_file.py` se queda con la comparación dentro, porque mypy la necesita para entender la plataforma. Las funciones que solo montan interfaces de tkinter o parsers de `argparse` pueden pasar de 15 líneas si son una lista de widgets o de argumentos.

## Comandos

Local, con Docker (`./stack`): `./stack build`, `./stack up`, `./stack test`, `./stack ruff`, `./stack format`, `./stack mypy src tests`.

Sin Docker (por ejemplo, en Claude Code en la web), con uv:

```bash
uv sync
uv run pytest
uv run ruff check --fix && uv run ruff format
uv run mypy src tests
```

Antes de dar un cambio por bueno: pytest, ruff y mypy sin errores.

## Estructura

Una tubería (`pipeline.DataPipeline`) que, una vez por intervalo, pide datos a un *reader*, los pasa por *transformers* y los da a cada *sender*. Cada pieza tiene una clase de configuración de pydantic (`...Config`) registrada en `builder.py` y en las uniones discriminadas de `readers/sequence.py` y `settings.py`; una pieza nueva va en los tres sitios.

- **Formato de la línea**: la clave de cada medida es `fieldN`, el número del campo de ThingSpeak, igual en todas las etapas. Los lectores (`readers/json_file.py`, `readers/json_log.py`, `readers/serial_port.py`) no tienen configuración de medidas ni unidades: heredan de `DataReaderBase` (`readers/abcs.py`): implementan `_get_data()`, que devuelve una lista de diccionarios (`{"key": ..., "value": ...}`, con `dtype` y `unit` si el lector los configura), y `get()` los instancia con `data_adapter.validate_python`. Los lectores de JSON no ponen `dtype`: `validate_python` lo decide por el tipo del valor (`DataInteger` si es entero, `DataFloat` si no, `DataString` si es texto, con la clave tal cual); un valor que no es válido (`true`, `null`, una lista, `NaN`) sale como `DataError` con su clave. Un lector de un solo valor (texto, simulado, hora) usa `build_data_dictionary(config, valor)`. `ThingSpeakSender` sube al campo de su nombre cada `Data` con clave `field1`..`field8` y se salta las demás. No hay mapeo de campos ni nombres de medidas en ningún sitio (ni en la ventana). Field 1 es la hora de la medición y viene en la línea (`field1`, la genera MakeCode; timestamp Unix en segundos (UTC) con la hora real), no la añade el programa.
- `upload.py`: monta la tubería de subida y valida lo que escribe el usuario y el fichero de datos (`verify_data_file`). La usan la ventana y la línea de órdenes.
- `gui.py`: la ventana de tkinter (`estacion-thingspeak.exe`), con las pestañas *Fichero*, *Log* y *USB*. **No sube nada: ejecuta la línea de órdenes** con `cli_runner.py` (otro proceso) y enseña lo que escribe por salida estándar (normal) y de errores (en rojo). La clave va por la variable de entorno, no por los argumentos. No tiene pruebas automáticas: la lógica que se pueda probar va en `upload.py`, `messages.py` o `cli_runner.py`, que no importan tkinter.
- `traffic.py`: `CountingTransport` cuenta los bytes en el socket TCP, por debajo de TLS, así que incluye el *handshake*; cada envío abre su conexión. `ThingSpeakSender` lo usa si se le da un `TrafficMeter`. Usa atributos privados de `httpcore` (`AnyIOStream._stream`): si se sube `httpx`, `tests/test_traffic.py` lo avisa.
- `ports.py`: busca el puerto de la micro:bit (identificadores USB 0D28:0204) para la pestaña USB y la orden `puertos`.
- `readers/serial_port.py`: lee el puerto de la micro:bit; en cada llamada vacía el búfer y se queda con la última línea completa.
- `cli_runner.py`: ejecuta la línea de órdenes para la ventana. En Windows `stop()` usa `taskkill /T` porque el `.exe` de la línea de órdenes arranca un segundo proceso, y espera pocos segundos a las últimas líneas para no dejar la ventana bloqueada.
- `messages.py`: traduce errores y logs a mensajes para la ventana.
- `cli.py`: línea de órdenes (`estacion-thingspeak fichero ...`, `log ...` y `usb ...`). `fichero` y `log` terminan solos al acabar el fichero (`run_until_stopped_or_end_of_file`); `usb` sigue hasta Ctrl+C. Va dentro del `.exe` de la ventana como `estacion-thingspeak-cli.exe`.
- **Lectores de ficheros JSON**: dos lectores con la misma base, `JsonObjectsReaderBase` (`readers/json_objects.py`, con `JsonFileFormatError` y `json_object_to_data_dictionaries`). Cada uno lee el fichero entero una sola vez, al crear el lector (no lo sigue si crece), y devuelve los valores de un objeto por llamada. Debe ser JSON válido en la forma de su lector: si no, lanza `JsonFileFormatError` con la línea del error (nada de tolerar comillas dobles repetidas, comas ni texto alrededor).
  - `readers/json_file.py` (`JsonFileReader`, `reader_type: json_file`): un documento JSON con una lista `[...]` de objetos y nada más (`json.loads`). Un elemento de la lista que no es objeto no tiene línea, porque el decodificador no la da.
  - `readers/json_log.py` (`JsonLogReader`, `reader_type: json_log`): un objeto JSON completo por línea, como escribe la consola de MakeCode. Se ignoran las líneas vacías; un objeto repartido en varias líneas es un error.
  - **El lector lo decide la pestaña de la ventana, no el contenido del fichero**: *Fichero* usa `json_file` (orden `fichero`), *Log* usa `json_log` (orden `log`) y *USB* el lector del puerto serie (orden `usb`). `DataFileKind` (`"json_file"` o `"json_log"`) y `COMMAND_NAME_OF_FILE_KIND` están en `upload.py`; `build_upload_pipeline`, `verify_data_file` y `file_arguments` reciben el tipo. Un fichero en la pestaña equivocada da el error de formato con su línea. `verify_data_file` traduce los errores al español y las órdenes `fichero` y `log` no empiezan si el fichero está mal. El lector del puerto serie sí ignora las líneas que no son un objeto JSON válido (`parse_json_object` en `readers/serial_port.py`), porque lee un flujo que puede llegar a medias.
- `main.py` + `settings.py` + `config.example.yaml`: la tubería montada desde YAML, para desarrollo.

## Windows y el `.exe`

- El código tiene que funcionar en Windows: nada de módulos solo de Unix sin alternativa (ver el `fcntl` condicional en `readers/text_file.py`).
- `windows/build.ps1` construye con PyInstaller `dist/estacion-thingspeak-cli.exe` (con consola) y `dist/estacion-thingspeak.exe` (la ventana, sin consola, con el anterior dentro). Solo funciona en Windows.
- En Linux no se puede construir. El workflow `.github/workflows/windows-exe.yaml` se dispara **al publicar una release**: guarda los programas como artefacto (`estacion-thingspeak`) y los adjunta a la release. Las instrucciones de microbit-projects enlazan a las releases para descargarlo.

## Límites de ThingSpeak

La cuenta gratuita admite una subida cada 15 s y tira las más rápidas sin avisar: `MINIMUM_INTERVAL_S = 15`, 20 por defecto. Una respuesta `0` significa que no guardó la entrada (`ThingSpeakError`), normalmente por una clave mal puesta.
