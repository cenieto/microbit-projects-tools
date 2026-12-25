"""
Uploads the lines of a data file to ThingSpeak, one line per interval.

Both the command line (cli.py) and the window (gui.py) build their pipeline here. The
file has one JSON object per line, as the micro:bit of microbit-projects writes them:

    {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}

The key of each value is the name of the ThingSpeak field it goes to (field1 to field8),
so the line has the same format in every stage of microbit-projects and nothing has to be
configured: the readers turn every value into a Data and the sender posts the data whose
key is a field. In the station, field1 is the real time of the measurement (a Unix
timestamp in seconds), written by the micro:bit program like the other values.

User-facing messages are in Spanish: the users are children of about 11 who follow the
instructions of microbit-projects.
"""

import contextlib
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import httpx

from microbit_projects_tools.builder import build_reader
from microbit_projects_tools.line_errors import LineFormatError, LogModifiedError
from microbit_projects_tools.messages import describe_file_error
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline, DataPipelineConfig
from microbit_projects_tools.readers.abcs import ReaderAbstract
from microbit_projects_tools.readers.json_file import JsonFileReaderConfig
from microbit_projects_tools.readers.json_log import JsonLogReaderConfig
from microbit_projects_tools.readers.line_reader import LineFileReaderBase, ParsedLine
from microbit_projects_tools.readers.serial_port import SerialPortReaderConfig
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.senders.thingspeak import (
    SendReport,
    ThingSpeakSender,
    ThingSpeakSenderConfig,
    is_field_key,
)
from microbit_projects_tools.traffic import TrafficMeter

USB_READ_INTERVAL_S = 1.0
"""How often the USB mode looks at the port; an update is posted only if a line came."""

DEFAULT_INTERVAL_S = 20.0
MINIMUM_INTERVAL_S = 15.0
"""ThingSpeak, on a free account, drops updates that come faster than every 15 s."""


DataFileKind = Literal["json_file", "json_log"]
"""How a data file is read; both have one JSON object per line. "json_file" is a file
that is already finished: other programs cannot change it meanwhile, and the upload ends
with it. "json_log" is a file that another program may still be writing: the upload waits
for new lines. The tab of the window and the order of the command line decide it."""

COMMAND_NAME_OF_FILE_KIND: dict[DataFileKind, str] = {
    "json_file": "fichero",
    "json_log": "log",
}
"""The order of the command line that uploads each kind of data file."""


class UploadSettingsError(ValueError):
    """
    Raised when the settings of an upload are wrong; the message is for the user.
    """


def check_api_key(api_key: str) -> str:
    """
    Returns the write API key without spaces around it.

    Raises:
        UploadSettingsError: If it is empty or has spaces inside.
    """
    stripped_key = api_key.strip()
    is_key_empty = not stripped_key
    has_spaces_inside = any(character.isspace() for character in stripped_key)
    if is_key_empty:
        raise UploadSettingsError("Falta la clave de escritura (Write API Key).")
    if has_spaces_inside:
        raise UploadSettingsError("La clave de escritura no puede tener espacios.")
    return stripped_key


def check_channel_id(text: str | int) -> int:
    """
    Returns the number of the ThingSpeak channel.

    Raises:
        UploadSettingsError: If it is empty or not a whole number above 0.
    """
    try:
        channel_id = int(str(text).strip())
    except ValueError:
        raise UploadSettingsError(
            "El número del canal (Channel ID) tiene que ser un número, por ejemplo "
            "1234567."
        ) from None
    is_channel_id_not_positive = channel_id <= 0
    if is_channel_id_not_positive:
        raise UploadSettingsError("El número del canal (Channel ID) no es válido.")
    return channel_id


def check_interval(text: str | float) -> float:
    """
    Returns the seconds between two uploads.

    Raises:
        UploadSettingsError: If it is not a number or is below MINIMUM_INTERVAL_S.
    """
    try:
        seconds = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise UploadSettingsError(
            f"Los segundos entre envíos tienen que ser un número, no {text!r}."
        ) from None
    is_interval_too_short = not seconds >= MINIMUM_INTERVAL_S
    if is_interval_too_short:
        raise UploadSettingsError(
            f"Los segundos entre envíos tienen que ser {MINIMUM_INTERVAL_S:g} o más: "
            "ThingSpeak tira los datos que llegan más deprisa."
        )
    return seconds


def check_file(path: str | Path) -> Path:
    """
    Returns the path of the data file.

    Raises:
        UploadSettingsError: If no file is given or it does not exist.
    """
    is_path_empty = not str(path).strip()
    if is_path_empty:
        raise UploadSettingsError("Elige el fichero de datos.")
    file_path = Path(path)
    does_file_exist = file_path.is_file()
    if not does_file_exist:
        raise UploadSettingsError(f"No encuentro el fichero {file_path}.")
    return file_path


class CallbackSender(SenderAbstract):
    """
    Sender that hands the data of each cycle to a function, e.g. to tell the user.
    """

    def __init__(self, on_data: Callable[[list[Data]], None]):
        """
        Args:
            on_data: Called with the data of each cycle.
        """
        super().__init__(SenderAbstractConfig(sender_type="callback"))
        self.on_data = on_data

    async def send(self, data: list[Data]) -> None:
        """
        Calls on_data with the data.
        """
        self.on_data(data)


def build_upload_pipeline(
    api_key: str,
    file_reader: LineFileReaderBase,
    interval_s: float = DEFAULT_INTERVAL_S,
    channel_id: int | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    on_entry: Callable[[str, dict[str, str]], None] | None = None,
    on_data: Callable[[list[Data]], None] | None = None,
    on_report: Callable[[SendReport], None] | None = None,
    meter: TrafficMeter | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads the lines of a data file to ThingSpeak.

    Each cycle reads the next line of the file and posts its values; nothing is posted
    if there are no more lines. The file is not modified.

    Args:
        api_key: The write API key of the channel.
        file_reader: The reader of the data file, see build_data_file_reader.
        interval_s: Seconds between two uploads.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
        on_entry: Called after each stored update with its entry number and fields.
        on_data: Called with the data of each cycle, uploaded or not; an empty list
            means that the file has no more lines for now.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates, handshake included.

    Raises:
        UploadSettingsError: If the API key is wrong.
    """
    return assemble_pipeline(
        reader=file_reader,
        api_key=api_key,
        interval_s=interval_s,
        channel_id=channel_id,
        transport=transport,
        on_entry=on_entry,
        on_data=on_data,
        on_report=on_report,
        meter=meter,
    )


def build_usb_pipeline(
    api_key: str,
    port: str,
    channel_id: int | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    on_entry: Callable[[str, dict[str, str]], None] | None = None,
    on_data: Callable[[list[Data]], None] | None = None,
    on_report: Callable[[SendReport], None] | None = None,
    meter: TrafficMeter | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads what the micro:bit writes to its USB port.

    Every USB_READ_INTERVAL_S the port is read: everything that arrived is taken, only
    the last line is used, and an update is posted only if there was one.

    Args:
        api_key: The write API key of the channel.
        port: The serial port of the micro:bit, e.g. COM3.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
        on_entry: Called after each stored update with its entry number and fields.
        on_data: Called with the data of each cycle, uploaded or not.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates, handshake included.

    Raises:
        UploadSettingsError: If the port or the API key are wrong.
    """
    port_name = port.strip()
    is_port_name_empty = not port_name
    if is_port_name_empty:
        raise UploadSettingsError("Elige el puerto de la micro:bit, por ejemplo COM3.")
    return assemble_pipeline(
        reader=build_reader(SerialPortReaderConfig(port=port_name)),
        api_key=api_key,
        interval_s=USB_READ_INTERVAL_S,
        channel_id=channel_id,
        transport=transport,
        on_entry=on_entry,
        on_data=on_data,
        on_report=on_report,
        meter=meter,
    )


def build_data_file_reader(
    file_path: Path, file_kind: DataFileKind
) -> LineFileReaderBase:
    """
    Builds the reader of a data file of the given kind; the file is not opened yet.

    The reader does not check the format by itself: verify_data_file_reader does it,
    and also checks the fields and the numbers.

    Args:
        file_path: The data file.
        file_kind: How it is read, see DataFileKind.
    """
    is_finished_file = file_kind == "json_file"
    configuration: JsonFileReaderConfig | JsonLogReaderConfig
    if is_finished_file:
        configuration = JsonFileReaderConfig(
            file_path=file_path, verify_format_before_sending=False
        )
    else:
        configuration = JsonLogReaderConfig(
            file_path=file_path, verify_format_before_sending=False
        )
    return cast(LineFileReaderBase, build_reader(configuration))


def assemble_pipeline(
    reader: ReaderAbstract[Data],
    api_key: str,
    interval_s: float,
    channel_id: int | None,
    transport: httpx.AsyncBaseTransport | None,
    on_entry: Callable[[str, dict[str, str]], None] | None,
    on_data: Callable[[list[Data]], None] | None,
    on_report: Callable[[SendReport], None] | None,
    meter: TrafficMeter | None,
) -> DataPipeline:
    """
    Puts together a reader and the ThingSpeak sender.

    Args:
        reader: The reader of the data: of a file or of a serial port.
        api_key: The write API key of the channel.
        interval_s: Seconds between two cycles.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak.
        on_entry: Called after each stored update.
        on_data: Called with the data of each cycle.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates.
    """
    senders = build_senders(
        api_key, channel_id, transport, on_entry, on_data, on_report, meter
    )
    return DataPipeline(
        config=DataPipelineConfig(interval_s=interval_s),
        reader=reader,
        senders=senders,
    )


def build_senders(
    api_key: str,
    channel_id: int | None,
    transport: httpx.AsyncBaseTransport | None,
    on_entry: Callable[[str, dict[str, str]], None] | None,
    on_data: Callable[[list[Data]], None] | None,
    on_report: Callable[[SendReport], None] | None,
    meter: TrafficMeter | None,
) -> list[SenderAbstract]:
    """
    Builds the ThingSpeak sender and, if on_data is given, the sender that calls it.

    Args:
        api_key: The write API key of the channel.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak.
        on_entry: Called after each stored update.
        on_data: Called with the data of each cycle.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates.

    Raises:
        UploadSettingsError: If the API key is wrong.
    """
    thingspeak_sender = ThingSpeakSender(
        ThingSpeakSenderConfig(channel_id=channel_id, api_key=check_api_key(api_key)),
        transport=transport,
        on_entry=on_entry,
        on_report=on_report,
        meter=meter,
    )
    senders: list[SenderAbstract] = [thingspeak_sender]
    has_data_listener = on_data is not None
    if has_data_listener:
        senders.append(CallbackSender(cast(Callable[[list[Data]], None], on_data)))
    return senders


def is_end_of_file(data: list[Data]) -> bool:
    """
    Tells whether the data of a cycle is empty: a finished file has no more lines.
    """
    return not data


MAXIMUM_PROBLEMS_LISTED = 5


@dataclass
class FileVerification:
    """
    The result of checking the format of a data file.
    """

    line_count: int = 0
    """Lines with a JSON object."""
    problems: list[str] = field(default_factory=list)
    """What is wrong, in Spanish, for the user; empty if the file is fine."""

    @property
    def is_valid(self) -> bool:
        """
        Tells whether nothing is wrong in the file.
        """
        return not self.problems

    @property
    def is_list_of_problems_full(self) -> bool:
        """
        Tells whether there are already as many problems as are told to the user.
        """
        return len(self.problems) >= MAXIMUM_PROBLEMS_LISTED


def verify_data_file(file_path: Path, file_kind: DataFileKind) -> FileVerification:
    """
    Checks that a data file has the format the upload expects, and closes it.

    Args:
        file_path: The data file.
        file_kind: How it is read, see DataFileKind.

    Returns:
        How many lines with data the file has and what is wrong.
    """
    with contextlib.closing(build_data_file_reader(file_path, file_kind)) as reader:
        return verify_data_file_reader(reader, file_kind)


def verify_data_file_reader(
    file_reader: LineFileReaderBase, file_kind: DataFileKind
) -> FileVerification:
    """
    Checks the whole data file of a reader, which goes back to the beginning.

    Every line must be a JSON object, its keys the name of a ThingSpeak field (field1 to
    field8) and its values numbers. A finished file must have data; a log may still be
    empty.

    Args:
        file_reader: The reader of the data file.
        file_kind: How it is read, see DataFileKind.

    Returns:
        How many lines with data the file has and what is wrong. At most
        MAXIMUM_PROBLEMS_LISTED problems are given; a line that is not a JSON object
        gives just one.
    """
    verification = FileVerification()
    try:
        verify_every_line(file_reader, verification)
    except (OSError, LineFormatError, LogModifiedError) as error:
        return FileVerification(problems=[describe_file_error(error)])

    is_finished_file = file_kind == "json_file"
    has_no_data = verification.line_count == 0
    is_finished_file_without_data = is_finished_file and has_no_data
    if is_finished_file_without_data:
        verification.problems.append("El fichero no tiene ninguna línea con datos.")
    return verification


def verify_every_line(
    file_reader: LineFileReaderBase, verification: FileVerification
) -> None:
    """
    Counts the lines of a data file and adds what is wrong in their keys and values.

    Args:
        file_reader: The reader of the data file.
        verification: Where the lines are counted and the problems are added.

    Raises:
        OSError: If the file cannot be read.
        LineFormatError: If a line is not a JSON object.
        LogModifiedError: If a log was modified while it was read.
    """
    keys_already_told: set[str] = set()
    for parsed_line in file_reader.parse_every_line():
        verification.line_count += 1
        verify_values_of_line(parsed_line, verification, keys_already_told)


def verify_values_of_line(
    parsed_line: ParsedLine,
    verification: FileVerification,
    keys_already_told: set[str],
) -> None:
    """
    Checks every key and value of a line.

    Args:
        parsed_line: The line.
        verification: Where the problems are added.
        keys_already_told: The wrong keys that already have a problem; it is added to.
    """
    for data_dictionary in parsed_line.data_dictionaries:
        if verification.is_list_of_problems_full:
            return
        verify_key_and_value_of_line(
            parsed_line.line_number,
            data_dictionary["key"],
            data_dictionary["value"],
            verification,
            keys_already_told,
        )


def verify_key_and_value_of_line(
    line_number: int,
    key: str,
    value: Any,
    verification: FileVerification,
    keys_already_told: set[str],
) -> None:
    """
    Checks that a key is a ThingSpeak field and its value a number, and adds what is
    wrong to the verification. A wrong key is told only once.

    Args:
        line_number: The number of the line that holds the key, starting at 1.
        key: The key of the JSON object.
        value: The value of the key.
        verification: Where the problems are added.
        keys_already_told: The wrong keys that already have a problem; it is added to.
    """
    is_field = is_field_key(key)
    is_key_already_told = key in keys_already_told
    if not is_field:
        if not is_key_already_told:
            keys_already_told.add(key)
            verification.problems.append(
                f"La clave {key!r} no es un campo de ThingSpeak: tiene que "
                "ser field1, field2... hasta field8."
            )
        return
    is_number = is_finite_number(value)
    if not is_number:
        verification.problems.append(
            f"En la línea {line_number}, el valor de {key} no es un número."
        )


def is_finite_number(value: Any) -> bool:
    """
    Tells whether a value of a line is a number that ThingSpeak can store: an int
    or a float that is not NaN or infinite. A bool is not a number here.
    """
    is_bool = isinstance(value, bool)
    is_int_or_float = isinstance(value, int | float)
    is_number = is_int_or_float and not is_bool
    if is_number:
        return math.isfinite(value)
    return False
