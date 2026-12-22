# microbit-projects-tools

Programas de ordenador que acompañan a las instrucciones de
[microbit-projects](https://github.com/cenieto/microbit-projects) (la estación meteorológica). Hoy hay uno: `estacion-thingspeak`, que sube a ThingSpeak las medidas de un fichero de datos, una línea por intervalo.

## Quién lo usa

Niños de unos 11 años, con un adulto, en **Windows**, siguiendo las etapas de microbit-projects. Por eso:

- Todo lo que ve el usuario va **en español**, en frases cortas y sin jerga. Los errores dicen qué revisar ("Revisa la clave de escritura"), no la excepción.
- Docstrings, comentarios, nombres y logs van **en inglés**. Los textos de usuario salen de `messages.py`, `upload.py` (errores de `UploadSettingsError`), `gui.py` y `cli.py`.
- Si cambias algo que el usuario ve (textos de la ventana, mensajes, valores por defecto, campos), revisa también las páginas de microbit-projects que lo describen: `etapa-0-thingspeak.md` y `etapa-1-simulador.md` citan textos exactos de la ventana.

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

- `upload.py`: monta la tubería de subida a partir del mapeo *field → nombre de variable* y valida lo que escribe el usuario. La usan la ventana y la línea de órdenes. `UPLOAD_TIME = "(hora de subida)"` es el nombre especial del momento del envío.
- `gui.py`: la ventana de tkinter (`estacion-thingspeak.exe`). La tubería corre en un hilo con su propio bucle de asyncio y habla con la ventana solo por una `queue.Queue`. No tiene pruebas automáticas: la lógica que se pueda probar va en `upload.py` o `messages.py`, que no importan tkinter.
- `messages.py`: traduce errores y logs a mensajes para la ventana.
- `cli.py`: línea de órdenes (`estacion-thingspeak fichero ...`), que no va dentro del `.exe`.
- `readers/makecode_file.py`: lee un objeto JSON por línea (del primer `{` al último `}`), sigue el fichero si crece y acepta una lista JSON con un objeto por línea.
- `main.py` + `settings.py` + `config.example.yaml`: la tubería montada desde YAML, para desarrollo.

## Windows y el `.exe`

- El código tiene que funcionar en Windows: nada de módulos solo de Unix sin alternativa (ver el `fcntl` condicional en `readers/text_file.py`).
- `windows/build.ps1` construye `dist/estacion-thingspeak.exe` con PyInstaller (un solo fichero, sin consola). Solo funciona en Windows.
- En Linux no se puede construir. El workflow `.github/workflows/windows-exe.yaml` lo construye en cada push (artefacto `estacion-thingspeak`) y, con una etiqueta `v*`, lo adjunta a la release de esa etiqueta. Las instrucciones de microbit-projects enlazan a las releases para descargarlo.

## Límites de ThingSpeak

La cuenta gratuita admite una subida cada 15 s y tira las más rápidas sin avisar: `MINIMUM_INTERVAL_S = 15`, 20 por defecto. Una respuesta `0` significa que no guardó la entrada (`ThingSpeakError`), normalmente por una clave mal puesta.

## Pendiente

La etapa 2 de microbit-projects describe `estacion-thingspeak.exe usb --clave ... --puerto COM3`: leer la micro:bit por el puerto serie y subir cada línea al llegar. No existe todavía, y el `.exe` ya no tiene modo terminal, así que tendrá que ser una opción de la ventana (por ejemplo, elegir puerto en vez de fichero).
