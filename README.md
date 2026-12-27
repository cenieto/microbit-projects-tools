# Herramientas para los proyectos con micro:bit

Programas de ordenador que acompañan a los [proyectos con micro:bit](https://github.com/cenieto/microbit-projects).

## `estacion-thingspeak`

Sube a [ThingSpeak](https://thingspeak.com) las medidas de la estación meteorológica. La micro:bit escribe por el puerto serie una línea JSON cada 20 segundos. **El formato es el mismo en todas las etapas**: la clave de cada medida es el nombre del campo de ThingSpeak al que va (`field1`..`field8`). El programa no sabe qué mide cada campo: lee los números de la línea y sube cada uno al campo de su clave.

```json
{"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}
```

El `field1` es la hora real de la medición, un timestamp Unix en segundos, UTC (`1798101720` es el 24/12/2026 a las 08:42:00 UTC): la escribe el programa de MakeCode en la línea, igual que las demás medidas. El programa no añade nada.

### La ventana: `estacion-thingspeak.exe`

En Windows, el programa es una ventana (`estacion-thingspeak.exe`, sin instalar nada) en la que se escribe:

1. El **número del canal** (*Channel ID*) y la **clave de escritura** (*Write API Key*).
2. De dónde vienen los datos, en una de las dos pestañas:
    - **Fichero**: un fichero **ya terminado** con un objeto JSON en cada línea, como el de la etapa 0 o el que guarda la consola de MakeCode. Se ponen los **segundos entre envíos** (20 por defecto, 15 como mínimo, que es lo que acepta ThingSpeak gratis) y se elige el **fichero** con el ratón. Al elegirlo, la ventana comprueba su formato y dice si está bien. Lo envía entero y se para solo.
    - **USB**: el **puerto** de la micro:bit (por ejemplo `COM3`). **Buscar puertos** lo detecta solo: reconoce la micro:bit por sus identificadores USB (0D28:0204) y la deja elegida. El programa mira el cable cada segundo, coge todo lo que ha llegado y sube solo la última línea. Si no ha llegado nada, no sube nada. Además, cada 10 segundos le dice la hora del ordenador a la micro:bit (`hora:1798101720`), para el bloque **hora real** de la extensión [`hora-real`](https://github.com/cenieto/microbit-projects-extensions).

**Empezar a enviar** arranca y **Parar** detiene. En el cuadro de mensajes de abajo salen el resultado de la comprobación del fichero y el de cada envío (`Entrada N subida: ... (HTTPS 200; este mensaje ha gastado ...)`), o qué ha fallado.

La ventana no sube nada por sí misma: ejecuta la línea de órdenes (`estacion-thingspeak-cli.exe`, que lleva dentro) y enseña lo que escribe. Lo que hace la ventana es lo que hacen las órdenes `fichero` y `usb` de abajo. La orden `log` solo está en la línea de órdenes.

**El consumo de datos.** El programa cuenta los bytes que pasan por la conexión, con el saludo de cada envío (el *handshake* de HTTPS), porque eso es lo que cobra una tarifa de datos. Cada envío abre su propia conexión, como hará la micro:bit con el módem. Tras cada mensaje dice cuánto ha gastado, la media por mensaje y el total, y calcula el consumo al día a ese ritmo. Con un fichero, al acabar las líneas escribe además el resumen: mensajes enviados, consumo total en MB, consumo medio por mensaje y consumo al día. 1 KB son 1000 bytes y 1 MB son 1 000 000 de bytes. No se cuentan las cabeceras TCP/IP de cada paquete (unos 40 bytes), que añade el sistema operativo.

Los ficheros de datos tienen un objeto JSON completo en cada línea (las líneas vacías se ignoran):

```json
{"field1":1798101720,"field2":20,"field3":1013,"field4":50,"field5":3.9}
{"field1":1798101740,"field2":21,"field3":1012,"field4":52,"field5":3.9}
```

Si una línea tiene algo que no es eso (comillas dobles repetidas, texto alrededor, una coma de más, corchetes...), el programa no sube nada y dice en qué línea está el error. El fichero no se modifica ni se guarda en memoria: el programa lo recorre de arriba abajo, una línea por envío.

- Con **Fichero** (orden `fichero`), todas las líneas, también la última, tienen que terminar con un salto de línea. En Windows, mientras se envía, los demás programas pueden leer el fichero, pero no cambiarlo. En Linux el bloqueo es solo un aviso (`flock`): un programa que no lo mire puede cambiarlo.
- Con la orden `log`, los demás programas pueden añadir líneas al final. Una última línea sin salto se deja para cuando esté completa. Si cambia la parte ya leída, el programa se para y lo dice.

### Construir el `.exe`

Hace falta Windows con Python 3.12 o más nuevo, desde la raíz del repositorio:

```
powershell -ExecutionPolicy Bypass -File windows\build.ps1
```

Deja en `dist\` dos programas: `estacion-thingspeak-cli.exe` (la línea de órdenes) y `estacion-thingspeak.exe` (la ventana, que lleva la anterior dentro).

El workflow [windows-exe.yaml](.github/workflows/windows-exe.yaml) los construye en GitHub **cuando se publica una *release***: los guarda como artefacto descargable de la ejecución (`estacion-thingspeak`) y los adjunta a la *release*, que es donde enlazan las instrucciones de microbit-projects. También se puede lanzar a mano desde la pestaña *Actions*.

### La línea de órdenes

```
estacion-thingspeak fichero --canal 1234567 --clave CLAVE --fichero datos.txt
estacion-thingspeak log --canal 1234567 --clave CLAVE --fichero registro.txt
estacion-thingspeak usb --canal 1234567 --clave CLAVE --puerto COM3
estacion-thingspeak puertos
```

`puertos` escribe los puertos USB del ordenador y dice cuál es la micro:bit, para darlo a `--puerto`.

| Argumento | Para qué sirve |
|---|---|
| `--canal` | Número del canal de ThingSpeak (*Channel ID*) |
| `--clave` | Clave de escritura (*Write API Key*). Si no se pone, se lee de la variable de entorno `THINGSPEAK_API_KEY` |
| `--fichero` | (`fichero`, `log`) Fichero de datos |
| `--intervalo` | (`fichero`, `log`) Segundos entre dos subidas: 20 por defecto, 15 como mínimo |
| `--puerto` | (`usb`) Puerto de la micro:bit |

`fichero` y `log` suben una línea por intervalo y no modifican el fichero. `fichero` escribe el resumen del consumo de datos cuando se acaba, y termina. `log` espera líneas nuevas y `usb` mira el puerto cada segundo y sube la última línea que ha llegado, los dos hasta que se paran con `Ctrl+C`. `fichero` también se puede parar con `Ctrl+C` antes de que acabe. Los mensajes normales salen por la salida estándar y los problemas por la de errores.

Cada línea va a una entrada del canal:

| Campo | Clave de la línea | Dato |
|---|---|---|
| Field 1 | `field1` | Hora real de la medición, timestamp Unix en segundos (la escribe MakeCode) |
| Field 2 | `field2` | Temperatura |
| Field 3 | `field3` | Presión |
| Field 4 | `field4` | Humedad |
| Field 5 | `field5` | Batería |

## Cómo está hecho

El programa es una tubería (`DataPipeline`) que, una vez por intervalo, pide los datos a un *reader*, los pasa por los *transformers* y se los da a cada *sender*:

- `readers/line_readers/abcs.py`: `LineReaderBase`, el lector genérico de líneas, base de los de ficheros. Junta un *chunker*, que saca las líneas de la fuente (`line_chunkers/`: fichero terminado o log), y un *parser*, que entiende cada línea (`line_parsers/`: JSON, un valor suelto o valores separados por comas).
- `readers/line_readers/line_file_readers/`: los lectores de ficheros; cada llamada devuelve los datos de la siguiente línea. En `file/`, los de un fichero terminado, y en `log/`, los de un fichero en el que otro programa sigue escribiendo. Hay tres en cada carpeta: un objeto JSON por línea (`JsonFileReader`, `JsonLogReader`), un valor por línea (`SingleValueTextFileReader`, `SingleValueLogFileReader`) y varios valores separados por comas (`CommaSeparatedTextFileReader`, `CommaSeparatedLogFileReader`).
- `ports.py`: busca el puerto de la micro:bit por sus identificadores USB.
- `readers/line_readers/serial_port.py`: `SerialPortReader`, con su propio *chunker* y su *parser* de JSON, vacía el búfer del puerto de la micro:bit y se queda con la última línea.
- `readers/timestamp.py`: la hora de la subida.
- `senders/thingspeak.py`: `ThingSpeakSender` sube los datos al canal con su clave de escritura.
- `traffic.py`: cuenta los bytes de la conexión, con el *handshake*, y calcula el consumo por mensaje y al día.
- `upload.py`: monta la tubería de subida y comprueba lo que escribe el usuario (y el fichero de datos: claves `field1`..`field8` y valores numéricos). La usan la ventana y la línea de órdenes.
- `gui.py`: la ventana (tkinter), con las pestañas *Fichero* y *USB*. Ejecuta la línea de órdenes con `cli_runner.py` y enseña lo que escribe.
- `cli_runner.py`: arranca la línea de órdenes en otro proceso y pasa a una cola cada línea que escribe.
- `messages.py`: traduce lo que pasa (errores de red, líneas sin JSON...) a mensajes cortos para la ventana.
- `cli.py`: la línea de órdenes (`fichero`, `log` y `usb`), que monta la tubería, cuenta el consumo y la ejecuta hasta que se acaba el fichero (`fichero`) o hasta `Ctrl+C` (`log` y `usb`).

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
./stack run "estacion-thingspeak usb --help"
./stack down           # Elimina el contenedor
```
