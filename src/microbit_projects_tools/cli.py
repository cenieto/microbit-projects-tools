"""
Command line of the weather station of microbit-projects.

    estacion-thingspeak fichero --canal 1234567 --clave CLAVE --fichero datos.txt
    estacion-thingspeak usb --canal 1234567 --clave CLAVE --puerto COM3
    estacion-thingspeak puertos

"fichero" reads the file with the measurements and uploads one line to ThingSpeak every
--intervalo seconds. "usb" reads the lines that the micro:bit writes to its USB port,
every second, and uploads the last one that arrived. "puertos" lists the serial ports
and says which one is the micro:bit. Both tell how much data the
messages use, handshake included. They run until Ctrl+C.

The window (gui.py) runs these orders and shows what they write: normal messages to the
standard output, problems to the standard error. The messages are in Spanish: the users
are children of about 11 who follow the instructions of microbit-projects.
"""

import argparse
import asyncio
import contextlib
import logging
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
import serial

from microbit_projects_tools import messages
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline
from microbit_projects_tools.ports import find_microbit_ports, list_serial_ports
from microbit_projects_tools.readers.serial_port import MICROBIT_BAUD_RATE
from microbit_projects_tools.senders.thingspeak import SendReport
from microbit_projects_tools.traffic import BYTES_PER_MEGABYTE, TrafficMeter
from microbit_projects_tools.upload import (
    DEFAULT_INTERVAL_S,
    MINIMUM_INTERVAL_S,
    STATION_FIELDS,
    UPLOAD_TIME,
    UploadSettingsError,
    build_upload_pipeline,
    build_usb_pipeline,
    check_fields,
    field_labels,
    is_end_of_file,
    verify_data_file,
)

PROGRAM_NAME = "estacion-thingspeak"
API_KEY_ENV = "THINGSPEAK_API_KEY"


def interval(text: str) -> float:
    """
    Parses --intervalo, refusing values below what ThingSpeak accepts.
    """
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"no es un número: {text!r}") from None
    if value < MINIMUM_INTERVAL_S:
        raise argparse.ArgumentTypeError(
            f"tiene que ser {MINIMUM_INTERVAL_S:g} o más: ThingSpeak tira los datos "
            "que llegan más deprisa"
        )
    return value


def field_mapping(text: str) -> tuple[int, str]:
    """
    Parses --campo, e.g. "2=field2", into the field number and the variable.
    """
    number_text, separator, name = text.partition("=")
    if not separator or not number_text.strip().isdigit():
        raise argparse.ArgumentTypeError(
            f"tiene que ser NÚMERO=VARIABLE, por ejemplo 2=field2, no {text!r}"
        )
    return int(number_text), name.strip()


def add_shared_arguments(command: argparse.ArgumentParser) -> None:
    """
    Adds the arguments that "fichero" and "usb" have in common.
    """
    command.add_argument(
        "--canal",
        type=int,
        required=True,
        help="número del canal de ThingSpeak (Channel ID)",
    )
    command.add_argument(
        "--clave",
        help="clave de escritura del canal (Write API Key); si no se pone, se usa la "
        f"variable de entorno {API_KEY_ENV}",
    )
    command.add_argument(
        "--campo",
        type=field_mapping,
        action="append",
        metavar="NÚMERO=VARIABLE",
        help="qué clave de la línea va en un campo, por ejemplo 2=field2; se puede "
        "poner varias veces. Si no se pone ninguno, cada campo lee la clave con su "
        "número (field1 va al Field 1, field2 al Field 2...)",
    )


def build_parser() -> argparse.ArgumentParser:
    """
    Returns the parser of the command line.
    """
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Sube a ThingSpeak las medidas de la estación meteorológica.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="ORDEN")

    file_command = commands.add_parser(
        "fichero",
        help="sube las líneas de un fichero de datos",
        description="Lee un fichero de datos y sube una línea a ThingSpeak cada "
        "--intervalo segundos. El fichero no se modifica. Si crece, sube también las "
        "líneas nuevas. Pulsa Ctrl+C para parar.",
    )
    add_shared_arguments(file_command)
    file_command.add_argument(
        "--fichero",
        type=Path,
        required=True,
        help="fichero con las líneas de la micro:bit",
    )
    file_command.add_argument(
        "--intervalo",
        type=interval,
        default=DEFAULT_INTERVAL_S,
        help=f"segundos entre dos subidas (por defecto {DEFAULT_INTERVAL_S:g}, "
        f"mínimo {MINIMUM_INTERVAL_S:g})",
    )

    usb_command = commands.add_parser(
        "usb",
        help="sube las medidas que la micro:bit escribe por el cable USB",
        description="Mira el puerto de la micro:bit cada segundo, coge lo que ha "
        "llegado y sube la última línea a ThingSpeak. Si no ha llegado nada, no sube "
        "nada. Pulsa Ctrl+C para parar.",
    )
    add_shared_arguments(usb_command)
    usb_command.add_argument(
        "--puerto",
        required=True,
        help="puerto de la micro:bit, por ejemplo COM3",
    )

    commands.add_parser(
        "puertos",
        help="busca el puerto USB en el que está la micro:bit",
        description="Escribe los puertos USB del ordenador y dice cuál es la micro:bit. "
        "Ese es el nombre (por ejemplo COM3) que hay que dar a la orden usb.",
    )
    return parser


class SpanishConsoleHandler(logging.Handler):
    """
    Logging handler that writes the problems to the standard error, in Spanish.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)

    def emit(self, record: logging.LogRecord) -> None:
        """
        Writes what messages.describe_record says about the record, if anything.
        """
        text = messages.describe_record(record)
        if text:
            print(text, file=sys.stderr, flush=True)


class ConsoleReporter:
    """
    Tells the user what the pipeline does: the messages uploaded, what they cost in
    data and what could not be read.
    """

    def __init__(
        self,
        names: dict[int, str],
        meter: TrafficMeter,
        seconds_between_messages: float | None = None,
        write: Callable[[str], None] | None = None,
        write_problem: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        """
        Args:
            names: Maps each field number to its variable name.
            meter: Counts the bytes of the messages.
            seconds_between_messages: If known (a file is sent at a fixed interval),
                the seconds between two messages, to tell the use per day. If None, it
                is measured from the time between messages.
            write: Writes a normal line; the default is the standard output.
            write_problem: Writes a problem; the default is the standard error.
            clock: Seconds, to measure the time between messages.
        """
        self.names = names
        self.meter = meter
        self.fixed_seconds_between_messages = seconds_between_messages
        self.write = write or (lambda text: print(text, flush=True))
        self.write_problem = write_problem or (
            lambda text: print(text, file=sys.stderr, flush=True)
        )
        self.clock = clock
        self.report_times: list[float] = []
        self.has_told_end_of_file = False
        self.last_problems: list[str] = []

    @property
    def seconds_between_messages(self) -> float | None:
        """
        The seconds between two messages: the fixed ones, or the measured average.
        """
        if self.fixed_seconds_between_messages is not None:
            return self.fixed_seconds_between_messages
        if len(self.report_times) < 2:
            return None
        elapsed = self.report_times[-1] - self.report_times[0]
        return elapsed / (len(self.report_times) - 1)

    def on_report(self, report: SendReport) -> None:
        """
        Tells that ThingSpeak stored an update, and what it cost.
        """
        self.report_times.append(self.clock())
        self.write(messages.describe_report(report, self.names, self.meter))
        if self.seconds_between_messages:
            daily = self.meter.estimate_daily_bytes(self.seconds_between_messages)
            self.write(
                "  Al día, a este ritmo: "
                f"{messages.format_bytes(daily)} "
                f"({messages.format_number(daily / BYTES_PER_MEGABYTE, 2)} MB)."
            )

    def on_data(self, data: list[Data]) -> None:
        """
        Tells what could not be read, and, when a file is used up, what it cost to
        send it.
        """
        problems = messages.describe_data_errors(data)
        for text in problems:
            if text not in self.last_problems:
                self.write_problem(text)
        self.last_problems = problems

    def on_end_of_file(self, data: list[Data]) -> None:
        """
        Tells, once, that a file has no lines left, with the use of data.
        """
        is_first_time = not self.has_told_end_of_file
        if is_first_time and is_end_of_file(data):
            self.has_told_end_of_file = True
            self.write("No quedan líneas por enviar.")
            self.print_summary()

    def print_summary(self) -> None:
        """
        Tells how much data the messages used.
        """
        if self.meter.request_count == 0:
            return
        for line in messages.describe_traffic_summary(
            self.meter, self.seconds_between_messages
        ):
            self.write(line)


def station_fields(requested: list[tuple[int, str]] | None) -> dict[int, str]:
    """
    Returns the fields to upload: those asked with --campo, or the ones of the station.

    Raises:
        UploadSettingsError: If they are wrong.
    """
    fields = dict(requested) if requested else dict(STATION_FIELDS)
    return check_fields(fields)


def build_file_pipeline(
    channel_id: int,
    api_key: str,
    file_path: Path,
    fields: dict[int, str],
    reporter: ConsoleReporter,
    interval_s: float = DEFAULT_INTERVAL_S,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads the lines of a data file to ThingSpeak.

    Args:
        channel_id: The ThingSpeak channel.
        api_key: The write API key of the channel.
        file_path: The file with the measurements.
        fields: Maps each field number to a variable name; see upload.check_fields.
        reporter: Tells the user what happens.
        interval_s: Seconds between two uploads.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
    """

    def on_data(data: list[Data]) -> None:
        reporter.on_data(data)
        reporter.on_end_of_file(data)

    return build_upload_pipeline(
        api_key=api_key,
        file_path=file_path,
        fields=fields,
        interval_s=interval_s,
        channel_id=channel_id,
        transport=transport,
        on_report=reporter.on_report,
        on_data=on_data,
        meter=reporter.meter,
    )


def build_serial_pipeline(
    channel_id: int,
    api_key: str,
    port: str,
    fields: dict[int, str],
    reporter: ConsoleReporter,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads what the micro:bit writes to its USB port.

    Args:
        channel_id: The ThingSpeak channel.
        api_key: The write API key of the channel.
        port: The serial port of the micro:bit, e.g. COM3.
        fields: Maps each field number to a variable name; see upload.check_fields.
        reporter: Tells the user what happens.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
    """
    return build_usb_pipeline(
        api_key=api_key,
        port=port,
        fields=fields,
        channel_id=channel_id,
        transport=transport,
        on_report=reporter.on_report,
        on_data=reporter.on_data,
        meter=reporter.meter,
    )


def port_can_be_opened(port: str) -> bool:
    """
    Tells whether the serial port can be opened, e.g. it is not in use by MakeCode.
    """
    try:
        serial.Serial(port, MICROBIT_BAUD_RATE, timeout=0).close()
    except (serial.SerialException, OSError):
        return False
    return True


def tell_file_verification(file_path: Path, fields: dict[int, str]) -> None:
    """
    Checks the format of the file and tells the result.
    """
    variables = [name for name in fields.values() if name != UPLOAD_TIME]
    verification = verify_data_file(file_path, variables)
    if verification.is_valid:
        print(
            f"El fichero está bien: {verification.line_count} líneas con datos.",
            flush=True,
        )
    for problem in verification.problems:
        print(f"Aviso: {problem}", file=sys.stderr, flush=True)


def tell_serial_ports() -> int:
    """
    Writes the serial ports of the computer and which one is the micro:bit.

    Returns:
        The exit status: 0 if exactly one micro:bit was found, 1 if not.
    """
    ports = list_serial_ports()
    microbits = find_microbit_ports(ports)
    if not ports:
        print(
            "No veo ningún puerto USB. Enchufa la micro:bit con un cable de datos.",
            flush=True,
        )
        return 1
    for port in ports:
        print(port.label, flush=True)
    if len(microbits) == 1:
        print(f"La micro:bit está en {microbits[0].device}.", flush=True)
    elif microbits:
        print(
            "Hay varias micro:bit enchufadas. Desenchufa las que no uses.", flush=True
        )
    else:
        print(
            "Ninguno de esos puertos parece una micro:bit. Prueba con otro cable: "
            "tiene que ser de datos, no solo de carga.",
            flush=True,
        )
    return 0 if len(microbits) == 1 else 1


END_OF_FILE_CHECK_INTERVAL_S = 0.2
"""How often to look whether the data file has been used up."""


async def run_until_stopped_or_end_of_file(
    pipeline: DataPipeline,
    reporter: "ConsoleReporter",
    stops_at_end_of_file: bool,
) -> None:
    """
    Runs the pipeline until it is cancelled or, if asked, until the file is used up.

    Args:
        pipeline: The pipeline to run.
        reporter: Tells when the file has no lines left (has_told_end_of_file).
        stops_at_end_of_file: True for a data file, which is sent once and then the
            program ends; False for the USB, which goes on until Ctrl+C.
    """
    pipeline_task = asyncio.create_task(pipeline.run())
    try:
        while not pipeline_task.done():
            has_to_stop = stops_at_end_of_file and reporter.has_told_end_of_file
            if has_to_stop:
                return
            await asyncio.sleep(END_OF_FILE_CHECK_INTERVAL_S)
        pipeline_task.result()
    finally:
        pipeline_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pipeline_task


def main(argv: Sequence[str] | None = None) -> int:
    """
    Runs the command line until Ctrl+C, or until the file is used up.

    Returns:
        The exit status: 0 after Ctrl+C, 1 if the port of the micro:bit cannot be
        opened. Wrong arguments exit with status 2.
    """
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "puertos":
        return tell_serial_ports()

    api_key = arguments.clave or os.environ.get(API_KEY_ENV)
    if not api_key:
        parser.error(f"falta la clave: usa --clave o la variable {API_KEY_ENV}")
    try:
        fields = station_fields(arguments.campo)
    except UploadSettingsError as error:
        parser.error(str(error))

    is_file_command = arguments.command == "fichero"
    if is_file_command and not arguments.fichero.is_file():
        parser.error(f"no encuentro el fichero {arguments.fichero}")

    logging.basicConfig(level=logging.WARNING, handlers=[SpanishConsoleHandler()])
    reporter = ConsoleReporter(
        names=field_labels(fields),
        meter=TrafficMeter(),
        seconds_between_messages=arguments.intervalo if is_file_command else None,
    )

    if is_file_command:
        tell_file_verification(arguments.fichero, fields)
        pipeline = build_file_pipeline(
            channel_id=arguments.canal,
            api_key=api_key,
            file_path=arguments.fichero,
            fields=fields,
            reporter=reporter,
            interval_s=arguments.intervalo,
        )
        print(
            f"Subiendo {arguments.fichero} al canal {arguments.canal}, una línea cada "
            f"{arguments.intervalo:g} segundos. Pulsa Ctrl+C para parar.",
            flush=True,
        )
    else:
        if not port_can_be_opened(arguments.puerto):
            print(
                f"No puedo abrir el puerto {arguments.puerto}. Comprueba el cable y "
                "el nombre del puerto, y cierra MakeCode en el navegador.",
                file=sys.stderr,
                flush=True,
            )
            return 1
        pipeline = build_serial_pipeline(
            channel_id=arguments.canal,
            api_key=api_key,
            port=arguments.puerto,
            fields=fields,
            reporter=reporter,
        )
        print(
            f"Leyendo la micro:bit en {arguments.puerto} y subiendo al canal "
            f"{arguments.canal} cada línea que llegue. Pulsa Ctrl+C para parar.",
            flush=True,
        )

    try:
        asyncio.run(
            run_until_stopped_or_end_of_file(
                pipeline, reporter, stops_at_end_of_file=is_file_command
            )
        )
    except KeyboardInterrupt:
        print("Parado.", flush=True)
        reporter.print_summary()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
