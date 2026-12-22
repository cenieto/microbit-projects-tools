# Herramientas para los proyectos con micro:bit

Programas de ordenador que acompañan a los [proyectos con micro:bit](https://github.com/cenieto/microbit-projects).

## `estacion-thingspeak`

Sube a [ThingSpeak](https://thingspeak.com) las medidas de la estación meteorológica. En la etapa 1, la micro:bit del simulador de MakeCode escribe por el puerto serie una línea JSON cada 20 segundos:

```json
{"temperatura":21,"presion":1013,"humedad":50,"bateria":3.9}
```

### La ventana: `estacion-thingspeak.exe`

En Windows, el programa es una ventana (`estacion-thingspeak.exe`, sin instalar nada) en la que se escribe:

1. La **clave de escritura** del canal (*Write API Key*).
2. Los **segundos entre envíos**: 20 por defecto, 15 como mínimo, que es lo que acepta ThingSpeak gratis.
3. **Qué variable va en cada campo** (*Field 1* a *Field 8*): el nombre de la variable tal como sale en el fichero. `(hora de subida)` es el momento del envío, en UTC (ISO 8601). Por defecto, los campos del canal de la estación (tabla de abajo).
4. El **fichero de datos**, que se elige con el ratón.

Con **Empezar a enviar** sube una línea por intervalo (la primera, al momento) y escribe abajo `Entrada N subida` con los valores, o qué ha fallado. Cuando se acaba el fichero sigue esperando, por si crece, hasta que se pulsa **Parar**.

Sirve un fichero con un objeto JSON por línea, como el que descarga la consola de MakeCode, y también un `.json` con una lista de objetos, uno por línea, como el de la etapa 0:

```json
[
{"temperatura":20,"presion":1013,"humedad":50,"bateria":3.9},
{"temperatura":21,"presion":1012,"humedad":52,"bateria":3.9}
]
```

Para construir el `.exe` hace falta Windows con Python 3.12 o más nuevo, desde la raíz del repositorio:

```
powershell -ExecutionPolicy Bypass -File windows\build.ps1
```

Lo deja en `dist\estacion-thingspeak.exe`. El workflow [windows-exe.yaml](.github/workflows/windows-exe.yaml) lo construye en GitHub en cada *push* y, con una etiqueta `v*` (por ejemplo `v0.2.0`), lo adjunta a la *release* de esa etiqueta.

### La línea de órdenes

El fichero que se descarga de la consola de MakeCode también se sube así:

```
estacion-thingspeak fichero --canal 1234567 --clave CLAVE --fichero datos.txt
```

| Argumento | Para qué sirve |
|---|---|
| `--canal` | Número del canal de ThingSpeak (*Channel ID*) |
| `--clave` | Clave de escritura (*Write API Key*). Si no se pone, se lee de la variable de entorno `THINGSPEAK_API_KEY` |
| `--fichero` | Fichero descargado de la consola de MakeCode |
| `--intervalo` | Segundos entre dos subidas: 20 por defecto, 15 como mínimo, que es lo que acepta ThingSpeak gratis |

El programa sube una línea por intervalo y escribe `Entrada N subida` por cada una. No modifica el fichero. Cuando se acaba, espera: si el fichero crece, sube también las líneas nuevas. Se para con `Ctrl+C`.

Se ignoran las líneas sin objeto JSON y lo que haya alrededor del objeto, así que también vale una exportación CSV de la consola. Cada línea va a una entrada del canal:

| Campo | Dato |
|---|---|
| Field 1 | Hora de la subida, en UTC (ISO 8601) |
| Field 2 | `temperatura` |
| Field 3 | `presion` |
| Field 4 | `humedad` |
| Field 5 | `bateria` |

## Cómo está hecho

El programa es una tubería (`DataPipeline`) que, una vez por intervalo, pide los datos a un *reader*, los pasa por los *transformers* y se los da a cada *sender*:

- `readers/makecode_file.py`: `MakeCodeFileReader` lee la siguiente línea del fichero y devuelve un `DataFloat` por medida.
- `readers/timestamp.py`: la hora de la subida.
- `senders/thingspeak.py`: `ThingSpeakSender` sube los datos al canal con su clave de escritura.
- `upload.py`: monta la tubería de subida a partir del mapeo de campos a variables y comprueba lo que escribe el usuario. La usan la ventana y la línea de órdenes.
- `gui.py`: la ventana (tkinter). La tubería corre en un hilo con su propio bucle de asyncio y le habla a la ventana por una cola.
- `messages.py`: traduce lo que pasa (errores de red, líneas sin JSON...) a mensajes cortos para la ventana.
- `cli.py`: la línea de órdenes, que monta la tubería y la ejecuta hasta `Ctrl+C`.

La tubería también se puede montar desde un fichero YAML: copia [config.example.yaml](config.example.yaml) a `config.yaml` (git lo ignora) y ejecuta `python -m microbit_projects_tools.main`.

## Desarrollo

Hace falta Docker. Desde la raíz del repositorio:

```bash
./stack build          # Construye la imagen
./stack up             # Arranca el contenedor con el repositorio montado en /app
./stack test           # pytest
./stack ruff           # ruff check --fix
./stack format         # ruff format
./stack mypy src tests # mypy
./stack run "estacion-thingspeak fichero --help"
./stack down           # Elimina el contenedor
```
