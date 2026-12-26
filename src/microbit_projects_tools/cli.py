"""
Command line of the weather station of microbit-projects.

    estacion-thingspeak fichero --canal 1234567 --clave CLAVE --fichero datos.txt
    estacion-thingspeak log --canal 1234567 --clave CLAVE --fichero datos.txt
    estacion-thingspeak usb --canal 1234567 --clave CLAVE --puerto COM3
    estacion-thingspeak puertos

"fichero" and "log" read a file with one JSON object per line and upload one line to
ThingSpeak every --intervalo seconds. "fichero" is for a file that is already finished:
other programs cannot change it meanwhile, and the order ends with the file. "log" is
for a file that another program is still writing: it waits for new lines until Ctrl+C.
"usb" reads the lines that the micro:bit writes to its USB port, every second, and
uploads the last one that arrived, until Ctrl+C. "puertos" lists the serial ports and
says which one is the micro:bit. The orders that upload tell how much data the messages
use, handshake included.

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
from typing import cast

import httpx
import serial

from microbit_projects_tools import messages
from microbit_projects_tools.line_errors import LineFormatError, LogModifiedError
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline
from microbit_projects_tools.ports import (
    SerialPortInfo,
    find_microbit_ports,
    list_serial_ports,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
)
from microbit_projects_tools.readers.line_readers.serial_port import MICROBIT_BAUD_RATE
from microbit_projects_tools.senders.thingspeak import SendReport
from microbit_projects_tools.traffic import BYTES_PER_MEGABYTE, TrafficMeter
from microbit_projects_tools.upload import (
    COMMAND_NAME_OF_FILE_KIND,
    DEFAULT_INTERVAL_S,
    MINIMUM_INTERVAL_S,
    DataFileKind,
    build_data_file_reader,
    build_upload_pipeline,
    build_usb_pipeline,
    is_end_of_file,
    verify_data_file_reader,
)

PROGRAM_NAME = "estacion-thingspeak"
API_KEY_ENV = "THINGSPEAK_API_KEY"


def parse_interval_in_seconds(text: str) -> float:
    """
    Parses --intervalo, refusing values below what ThingSpeak accepts.
    """
    try:
        seconds = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"no es un número: {text!r}") from None
    is_interval_too_short = seconds < MINIMUM_INTERVAL_S
    if is_interval_too_short:
        raise argparse.ArgumentTypeError(
            f"tiene que ser {MINIMUM_INTERVAL_S:g} o más: ThingSpeak tira los datos "
            "que llegan más deprisa"
        )
    return seconds


FILE_KIND_OF_COMMAND_NAME: dict[str, DataFileKind] = {
    command_name: file_kind
    for file_kind, command_name in COMMAND_NAME_OF_FILE_KIND.items()
}
"""The kind of data file that each order that uploads a file reads."""


def add_shared_arguments(command: argparse.ArgumentParser) -> None:
    """
    Adds the arguments that every order that uploads has in common.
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


def build_parser() -> argparse.ArgumentParser:
    """
    Returns the parser of the command line.
    """
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Sube a ThingSpeak las medidas de la estación meteorológica.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="ORDEN")
    add_file_command(
        commands,
        "json_file",
        "un fichero ya terminado, con un objeto JSON por línea",
        "Mientras tanto, otros programas no pueden cambiar el fichero. Al acabar las "
        "líneas, termina.",
    )
    add_file_command(
        commands,
        "json_log",
        "un fichero en el que otro programa sigue añadiendo líneas JSON",
        "Al acabar las líneas, espera a que lleguen más.",
    )
    add_usb_command(commands)
    add_ports_command(commands)
    return parser


def add_file_command(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
    file_kind: DataFileKind,
    file_description: str,
    what_happens_with_the_file: str,
) -> None:
    """
    Adds the order that uploads a data file of the given kind: "fichero" or "log".

    Args:
        commands: Where the order is added.
        file_kind: The kind of data file the order reads.
        file_description: What the file holds, in Spanish, for the help.
        what_happens_with_the_file: Whether others can change it and what happens at
            its end, in Spanish, for the help.
    """
    file_command = commands.add_parser(
        COMMAND_NAME_OF_FILE_KIND[file_kind],
        help=f"sube los datos de {file_description}",
        description=f"Lee {file_description}, y sube una línea a ThingSpeak cada "
        f"--intervalo segundos. {what_happens_with_the_file} Pulsa Ctrl+C para parar.",
    )
    add_shared_arguments(file_command)
    file_command.add_argument(
        "--fichero",
        type=Path,
        required=True,
        help="fichero con los datos de la micro:bit",
    )
    file_command.add_argument(
        "--intervalo",
        type=parse_interval_in_seconds,
        default=DEFAULT_INTERVAL_S,
        help=f"segundos entre dos subidas (por defecto {DEFAULT_INTERVAL_S:g}, "
        f"mínimo {MINIMUM_INTERVAL_S:g})",
    )


def add_usb_command(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """
    Adds the order "usb", which uploads what the micro:bit writes to its USB port.
    """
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


def add_ports_command(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """
    Adds the order "puertos", which tells which USB port is the micro:bit.
    """
    commands.add_parser(
        "puertos",
        help="busca el puerto USB en el que está la micro:bit",
        description="Escribe los puertos USB del ordenador y dice cuál es la micro:bit. "
        "Ese es el nombre (por ejemplo COM3) que hay que dar a la orden usb.",
    )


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
        message_text = messages.describe_record(record)
        if message_text:
            print(message_text, file=sys.stderr, flush=True)


class ConsoleReporter:
    """
    Tells the user what the pipeline does: the messages uploaded, what they cost in
    data and what could not be read.
    """

    def __init__(
        self,
        meter: TrafficMeter,
        seconds_between_messages: float | None = None,
        write: Callable[[str], None] | None = None,
        write_problem: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        """
        Args:
            meter: Counts the bytes of the messages.
            seconds_between_messages: If known (a file is sent at a fixed interval),
                the seconds between two messages, to tell the use per day. If None, it
                is measured from the time between messages.
            write: Writes a normal line; the default is the standard output.
            write_problem: Writes a problem; the default is the standard error.
            clock: Seconds, to measure the time between messages.
        """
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
        is_interval_fixed = self.fixed_seconds_between_messages is not None
        has_too_few_reports_to_measure = len(self.report_times) < 2
        if is_interval_fixed:
            return self.fixed_seconds_between_messages
        if has_too_few_reports_to_measure:
            return None
        seconds_elapsed = self.report_times[-1] - self.report_times[0]
        return seconds_elapsed / (len(self.report_times) - 1)

    def on_report(self, report: SendReport) -> None:
        """
        Tells that ThingSpeak stored an update, and what it cost.
        """
        self.report_times.append(self.clock())
        self.write(messages.describe_report(report, self.meter))
        seconds_between_messages = self.seconds_between_messages
        if seconds_between_messages:
            daily_bytes = self.meter.estimate_daily_bytes(seconds_between_messages)
            self.write(
                "  Al día, a este ritmo: "
                f"{messages.format_bytes(daily_bytes)} "
                f"({messages.format_number(daily_bytes / BYTES_PER_MEGABYTE, 2)} MB)."
            )

    def on_data(self, data: list[Data]) -> None:
        """
        Tells what could not be read, and, when a file is used up, what it cost to
        send it.
        """
        problems = messages.describe_data_errors(data)
        for problem_text in problems:
            is_new_problem = problem_text not in self.last_problems
            if is_new_problem:
                self.write_problem(problem_text)
        self.last_problems = problems

    def on_end_of_file(self, data: list[Data]) -> None:
        """
        Tells, once, that a file has no lines left, with the use of data.
        """
        is_first_time = not self.has_told_end_of_file
        is_file_used_up = is_end_of_file(data)
        should_tell_end_of_file = is_first_time and is_file_used_up
        if should_tell_end_of_file:
            self.has_told_end_of_file = True
            self.write("No quedan líneas por enviar.")
            self.print_summary()

    def print_summary(self) -> None:
        """
        Tells how much data the messages used.
        """
        has_sent_nothing = self.meter.request_count == 0
        if has_sent_nothing:
            return
        for line in messages.describe_traffic_summary(
            self.meter, self.seconds_between_messages
        ):
            self.write(line)


def build_file_pipeline(
    channel_id: int,
    api_key: str,
    file_reader: LineFileReaderBase,
    reporter: ConsoleReporter,
    stops_at_end_of_file: bool,
    interval_s: float = DEFAULT_INTERVAL_S,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads the lines of a data file to ThingSpeak.

    Args:
        channel_id: The ThingSpeak channel.
        api_key: The write API key of the channel.
        file_reader: The reader of the data file.
        reporter: Tells the user what happens.
        stops_at_end_of_file: True for a finished file: its end is told to the user;
            False for a log, which may still get new lines.
        interval_s: Seconds between two uploads.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
    """

    def on_data(data: list[Data]) -> None:
        reporter.on_data(data)
        if stops_at_end_of_file:
            reporter.on_end_of_file(data)

    return build_upload_pipeline(
        api_key=api_key,
        file_reader=file_reader,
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
    reporter: ConsoleReporter,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads what the micro:bit writes to its USB port.

    Args:
        channel_id: The ThingSpeak channel.
        api_key: The write API key of the channel.
        port: The serial port of the micro:bit, e.g. COM3.
        reporter: Tells the user what happens.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
    """
    return build_usb_pipeline(
        api_key=api_key,
        port=port,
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


def tell_file_verification(
    file_reader: LineFileReaderBase, file_kind: DataFileKind
) -> bool:
    """
    Checks the format of the data file of a reader and tells the result.

    Args:
        file_reader: The reader of the data file; it goes back to the beginning.
        file_kind: How the file is read, see DataFileKind.

    Returns:
        True if the file is fine; False if something is wrong (it is told on the
        standard error).
    """
    verification = verify_data_file_reader(file_reader, file_kind)
    if verification.is_valid:
        print(
            f"El fichero está bien: {verification.line_count} líneas con datos.",
            flush=True,
        )
    for problem in verification.problems:
        print(f"Error: {problem}", file=sys.stderr, flush=True)
    return verification.is_valid


def tell_serial_ports() -> int:
    """
    Writes the serial ports of the computer and which one is the micro:bit.

    Returns:
        The exit status: 0 if exactly one micro:bit was found, 1 if not.
    """
    ports = list_serial_ports()
    microbits = find_microbit_ports(ports)
    has_no_ports = not ports
    if has_no_ports:
        print(
            "No veo ningún puerto USB. Enchufa la micro:bit con un cable de datos.",
            flush=True,
        )
        return 1
    for port in ports:
        print(port.label, flush=True)
    print(describe_microbits_found(microbits), flush=True)
    is_exactly_one_microbit = len(microbits) == 1
    return 0 if is_exactly_one_microbit else 1


def describe_microbits_found(microbits: list[SerialPortInfo]) -> str:
    """
    Returns what to tell the user about the micro:bit ports that were found.

    Args:
        microbits: The ports that are a micro:bit.
    """
    is_exactly_one_microbit = len(microbits) == 1
    has_several_microbits = len(microbits) > 1
    if is_exactly_one_microbit:
        return f"La micro:bit está en {microbits[0].device}."
    if has_several_microbits:
        return "Hay varias micro:bit enchufadas. Desenchufa las que no uses."
    return (
        "Ninguno de esos puertos parece una micro:bit. Prueba con otro cable: "
        "tiene que ser de datos, no solo de carga."
    )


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
        stops_at_end_of_file: True for a finished file, which is sent once and then
            the program ends; False for a log and the USB, which go on until Ctrl+C.

    Raises:
        OSError, LineFormatError, LogModifiedError: If the data file cannot be read any
            more, or a line that was added is wrong.
    """
    pipeline_task = asyncio.create_task(pipeline.run())
    try:
        while True:
            is_pipeline_finished = pipeline_task.done()
            if is_pipeline_finished:
                break
            should_stop_now = stops_at_end_of_file and reporter.has_told_end_of_file
            if should_stop_now:
                return
            await asyncio.sleep(END_OF_FILE_CHECK_INTERVAL_S)
        pipeline_task.result()
    finally:
        pipeline_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pipeline_task


def does_order_stop_at_end_of_file(arguments: argparse.Namespace) -> bool:
    """
    Tells whether the order ends by itself: only "fichero", which reads a finished file.

    Args:
        arguments: The arguments of the order.
    """
    file_kind = FILE_KIND_OF_COMMAND_NAME.get(arguments.command)
    return file_kind == "json_file"


def start_file_upload(
    arguments: argparse.Namespace, api_key: str, reporter: ConsoleReporter
) -> DataPipeline | None:
    """
    Checks the data file, tells what is going to happen and builds its pipeline.

    Args:
        arguments: The arguments of the order "fichero" or "log".
        api_key: The write API key of the channel.
        reporter: Tells the user what happens.

    Returns:
        The pipeline, or None if the file is not valid (it is told to the user).
    """
    file_kind = FILE_KIND_OF_COMMAND_NAME[arguments.command]
    file_reader = build_data_file_reader(arguments.fichero, file_kind)
    is_file_valid = tell_file_verification(file_reader, file_kind)
    if not is_file_valid:
        file_reader.close()
        return None
    stops_at_end_of_file = does_order_stop_at_end_of_file(arguments)
    pipeline = build_file_pipeline(
        channel_id=arguments.canal,
        api_key=api_key,
        file_reader=file_reader,
        reporter=reporter,
        stops_at_end_of_file=stops_at_end_of_file,
        interval_s=arguments.intervalo,
    )
    print(
        f"Subiendo {arguments.fichero} al canal {arguments.canal}, una línea cada "
        f"{arguments.intervalo:g} segundos. Pulsa Ctrl+C para parar.",
        flush=True,
    )
    if not stops_at_end_of_file:
        print("Al acabar las líneas, espero a que lleguen más.", flush=True)
    return pipeline


def start_usb_upload(
    arguments: argparse.Namespace, api_key: str, reporter: ConsoleReporter
) -> DataPipeline | None:
    """
    Checks that the port opens, tells what is going to happen and builds its pipeline.

    Args:
        arguments: The arguments of the order "usb".
        api_key: The write API key of the channel.
        reporter: Tells the user what happens.

    Returns:
        The pipeline, or None if the port cannot be opened (it is told to the user).
    """
    can_open_port = port_can_be_opened(arguments.puerto)
    if not can_open_port:
        print(
            f"No puedo abrir el puerto {arguments.puerto}. Comprueba el cable y "
            "el nombre del puerto, y cierra MakeCode en el navegador.",
            file=sys.stderr,
            flush=True,
        )
        return None
    pipeline = build_serial_pipeline(
        channel_id=arguments.canal,
        api_key=api_key,
        port=arguments.puerto,
        reporter=reporter,
    )
    print(
        f"Leyendo la micro:bit en {arguments.puerto} y subiendo al canal "
        f"{arguments.canal} cada línea que llegue. Pulsa Ctrl+C para parar.",
        flush=True,
    )
    return pipeline


def read_api_key_or_exit(
    parser: argparse.ArgumentParser, arguments: argparse.Namespace
) -> str:
    """
    Returns the write API key, from --clave or from the environment.

    Exits with status 2 and a message if there is none.
    """
    api_key: str = arguments.clave or os.environ.get(API_KEY_ENV) or ""
    is_api_key_missing = not api_key
    if is_api_key_missing:
        parser.error(f"falta la clave: usa --clave o la variable {API_KEY_ENV}")
    return api_key


def exit_if_data_file_is_missing(
    parser: argparse.ArgumentParser, arguments: argparse.Namespace
) -> None:
    """
    Exits with status 2 and a message if the order uploads a file and the file does not
    exist.
    """
    is_file_command = arguments.command in FILE_KIND_OF_COMMAND_NAME
    is_file_missing = is_file_command and not arguments.fichero.is_file()
    if is_file_missing:
        parser.error(f"no encuentro el fichero {arguments.fichero}")


def run_pipeline_until_ctrl_c(
    pipeline: DataPipeline, reporter: ConsoleReporter, stops_at_end_of_file: bool
) -> int:
    """
    Runs the pipeline; on Ctrl+C tells "Parado." and the use of data. If the data file
    fails meanwhile, tells what is wrong and the use of data.

    Args:
        pipeline: The pipeline to run.
        reporter: Tells the user what happens.
        stops_at_end_of_file: Whether to end when the file is used up.

    Returns:
        The exit status: 0, or 1 if the data file failed.
    """
    try:
        asyncio.run(
            run_until_stopped_or_end_of_file(
                pipeline, reporter, stops_at_end_of_file=stops_at_end_of_file
            )
        )
    except KeyboardInterrupt:
        print("Parado.", flush=True)
        reporter.print_summary()
    except (OSError, LineFormatError, LogModifiedError) as error:
        error_text = messages.describe_file_error(error)
        print(f"Error: {error_text}", file=sys.stderr, flush=True)
        reporter.print_summary()
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """
    Runs the command line until Ctrl+C, or until a finished file is used up.

    Returns:
        The exit status: 0 if it ended well or after Ctrl+C, 1 if the data file is
        wrong or the port of the micro:bit cannot be opened. Wrong arguments exit with
        status 2.
    """
    parser = build_parser()
    arguments = parser.parse_args(argv)
    is_ports_command = arguments.command == "puertos"
    if is_ports_command:
        return tell_serial_ports()

    api_key = read_api_key_or_exit(parser, arguments)
    exit_if_data_file_is_missing(parser, arguments)
    logging.basicConfig(level=logging.WARNING, handlers=[SpanishConsoleHandler()])

    is_file_command = arguments.command in FILE_KIND_OF_COMMAND_NAME
    stops_at_end_of_file = does_order_stop_at_end_of_file(arguments)
    reporter = ConsoleReporter(
        meter=TrafficMeter(),
        seconds_between_messages=(
            arguments.intervalo if stops_at_end_of_file else None
        ),
    )
    pipeline: DataPipeline | None
    if is_file_command:
        pipeline = start_file_upload(arguments, api_key, reporter)
    else:
        pipeline = start_usb_upload(arguments, api_key, reporter)
    has_no_pipeline = pipeline is None
    if has_no_pipeline:
        return 1
    return run_pipeline_until_ctrl_c(
        cast(DataPipeline, pipeline), reporter, stops_at_end_of_file
    )


is_run_as_script = __name__ == "__main__"
if is_run_as_script:
    raise SystemExit(main())
