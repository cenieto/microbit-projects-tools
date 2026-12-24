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

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import httpx

from microbit_projects_tools.builder import build_reader
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline, DataPipelineConfig
from microbit_projects_tools.readers.json_file import (
    JsonFileReaderConfig,
    load_objects_of_json_file,
)
from microbit_projects_tools.readers.json_log import (
    JsonLogReaderConfig,
    load_objects_of_json_log,
)
from microbit_projects_tools.readers.json_objects import JsonFileFormatError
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
"""What a data file holds: "json_file" is a JSON list of objects, "json_log" is one JSON
object per line. The tab of the window and the order of the command line decide it."""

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
    file_path: Path,
    file_kind: DataFileKind,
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

    Each cycle reads the next object of the file and posts its values; nothing is posted
    once the file is used up. The file is read when the pipeline is built and it is not
    modified.

    Args:
        api_key: The write API key of the channel.
        file_path: The data file.
        file_kind: "json_file" for a JSON list of objects, "json_log" for one JSON
            object per line.
        interval_s: Seconds between two uploads.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
        on_entry: Called after each stored update with its entry number and fields.
        on_data: Called with the data of each cycle, uploaded or not; an empty list
            means that the file has no new line.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates, handshake included.

    Raises:
        UploadSettingsError: If the API key is wrong.
    """
    return assemble_pipeline(
        source=build_reader_configuration_for_data_file(file_path, file_kind),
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
        source=SerialPortReaderConfig(port=port_name),
        api_key=api_key,
        interval_s=USB_READ_INTERVAL_S,
        channel_id=channel_id,
        transport=transport,
        on_entry=on_entry,
        on_data=on_data,
        on_report=on_report,
        meter=meter,
    )


def build_reader_configuration_for_data_file(
    file_path: Path, file_kind: DataFileKind
) -> JsonFileReaderConfig | JsonLogReaderConfig:
    """
    Returns the configuration of the reader for a data file of the given kind.

    Args:
        file_path: The data file.
        file_kind: "json_file" for a JSON list of objects, "json_log" for one JSON
            object per line.
    """
    is_json_file = file_kind == "json_file"
    if is_json_file:
        return JsonFileReaderConfig(file_path=file_path)
    return JsonLogReaderConfig(file_path=file_path)


def load_objects_of_data_file(
    file_path: Path, file_kind: DataFileKind
) -> list[dict[str, Any]]:
    """
    Reads the objects of a data file with the reader of its kind.

    Args:
        file_path: The data file.
        file_kind: "json_file" for a JSON list of objects, "json_log" for one JSON
            object per line.

    Raises:
        OSError: If the file cannot be read.
        JsonFileFormatError: If the file is not valid for its reader.
    """
    is_json_file = file_kind == "json_file"
    if is_json_file:
        return load_objects_of_json_file(file_path)
    return load_objects_of_json_log(file_path)


def assemble_pipeline(
    source: JsonFileReaderConfig | JsonLogReaderConfig | SerialPortReaderConfig,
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
    Puts together a source of data and the ThingSpeak sender.

    Args:
        source: The reader of the data: a file or a serial port.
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
        reader=build_reader(source),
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
    Tells whether the data of a cycle is empty: the file has no new line.
    """
    return not data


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
        Tells whether the file has data and nothing wrong.
        """
        has_data = self.line_count > 0
        has_no_problems = not self.problems
        return has_data and has_no_problems


MAXIMUM_PROBLEMS_LISTED = 5


def verify_data_file(path: Path, file_kind: DataFileKind) -> FileVerification:
    """
    Checks that a data file has the format the upload expects.

    The file must be valid for its kind: a JSON list of objects (json_file.py) or one
    object per line (json_log.py). The keys of every object must be the name of a
    ThingSpeak field (field1 to field8) and its values must be numbers. The file is not
    modified.

    Args:
        path: The data file.
        file_kind: "json_file" for a JSON list of objects, "json_log" for one JSON
            object per line.

    Returns:
        How many objects the file has and what is wrong. At most
        MAXIMUM_PROBLEMS_LISTED problems are given; a file that is not valid JSON
        gives just one.
    """
    verification = FileVerification()
    try:
        json_objects = load_objects_of_data_file(path, file_kind)
    except OSError as error:
        verification.problems.append(
            f"No puedo leer el fichero: {error.strerror or error}."
        )
        return verification
    except JsonFileFormatError as error:
        verification.problems.append(describe_json_file_format_error(error))
        return verification

    verification.line_count = len(json_objects)
    keys_already_told: set[str] = set()
    for object_number, json_object in enumerate(json_objects, start=1):
        for key, value in json_object.items():
            verify_key_and_value_of_data_file(
                object_number, key, value, verification, keys_already_told
            )

    has_no_data_and_no_problems = (
        verification.line_count == 0 and not verification.problems
    )
    if has_no_data_and_no_problems:
        verification.problems.append("El fichero no tiene ninguna línea con datos.")
    del verification.problems[MAXIMUM_PROBLEMS_LISTED:]
    return verification


def describe_json_file_format_error(error: JsonFileFormatError) -> str:
    """
    Returns what to tell the user when the data file is not valid JSON.

    Args:
        error: What the reader found wrong.
    """
    has_line_number = error.line_number is not None
    if has_line_number:
        what_is_wrong = f"La línea {error.line_number} no está bien escrita."
    else:
        what_is_wrong = "El fichero no está bien escrito."
    return (
        f"{what_is_wrong} Mira si falta una coma, una comilla o "
        "una llave, o si sobra alguna (por ejemplo comillas repetidas o una coma al "
        "final)."
    )


def verify_key_and_value_of_data_file(
    object_number: int,
    key: str,
    value: Any,
    verification: FileVerification,
    keys_already_told: set[str],
) -> None:
    """
    Checks that a key is a ThingSpeak field and its value a number, and adds what is
    wrong to the verification. A wrong key is told only once.

    Args:
        object_number: The number of the measurement (object) that holds the key,
            starting at 1.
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
            f"En la medición {object_number}, el valor de {key} no es un número."
        )


def is_finite_number(value: Any) -> bool:
    """
    Tells whether a value of a JSON file is a number that ThingSpeak can store: an int
    or a float that is not NaN or infinite. A bool is not a number here.
    """
    is_bool = isinstance(value, bool)
    is_int_or_float = isinstance(value, int | float)
    is_number = is_int_or_float and not is_bool
    if is_number:
        return math.isfinite(value)
    return False
