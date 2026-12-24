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

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from microbit_projects_tools.builder import build_reader
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline, DataPipelineConfig
from microbit_projects_tools.readers.makecode_file import (
    JSON_LIST_LINES,
    MakeCodeFileReaderConfig,
    extract_object,
    to_number,
)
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
    key = api_key.strip()
    if not key:
        raise UploadSettingsError("Falta la clave de escritura (Write API Key).")
    if any(character.isspace() for character in key):
        raise UploadSettingsError("La clave de escritura no puede tener espacios.")
    return key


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
    if channel_id <= 0:
        raise UploadSettingsError("El número del canal (Channel ID) no es válido.")
    return channel_id


def check_interval(text: str | float) -> float:
    """
    Returns the seconds between two uploads.

    Raises:
        UploadSettingsError: If it is not a number or is below MINIMUM_INTERVAL_S.
    """
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise UploadSettingsError(
            f"Los segundos entre envíos tienen que ser un número, no {text!r}."
        ) from None
    if not value >= MINIMUM_INTERVAL_S:
        raise UploadSettingsError(
            f"Los segundos entre envíos tienen que ser {MINIMUM_INTERVAL_S:g} o más: "
            "ThingSpeak tira los datos que llegan más deprisa."
        )
    return value


def check_file(path: str | Path) -> Path:
    """
    Returns the path of the data file.

    Raises:
        UploadSettingsError: If no file is given or it does not exist.
    """
    if not str(path).strip():
        raise UploadSettingsError("Elige el fichero de datos.")
    file_path = Path(path)
    if not file_path.is_file():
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
    once the file is used up. If the file grows, the new lines are uploaded too. The
    file is not modified.

    Args:
        api_key: The write API key of the channel.
        file_path: The file with one JSON object per line.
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
        source=MakeCodeFileReaderConfig(file_path=file_path),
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
    if not port.strip():
        raise UploadSettingsError("Elige el puerto de la micro:bit, por ejemplo COM3.")
    return assemble_pipeline(
        source=SerialPortReaderConfig(port=port.strip()),
        api_key=api_key,
        interval_s=USB_READ_INTERVAL_S,
        channel_id=channel_id,
        transport=transport,
        on_entry=on_entry,
        on_data=on_data,
        on_report=on_report,
        meter=meter,
    )


def assemble_pipeline(
    source: MakeCodeFileReaderConfig | SerialPortReaderConfig,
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
    senders: list[SenderAbstract] = [
        ThingSpeakSender(
            ThingSpeakSenderConfig(
                channel_id=channel_id, api_key=check_api_key(api_key)
            ),
            transport=transport,
            on_entry=on_entry,
            on_report=on_report,
            meter=meter,
        )
    ]
    if on_data is not None:
        senders.append(CallbackSender(on_data))

    return DataPipeline(
        config=DataPipelineConfig(interval_s=interval_s),
        reader=build_reader(source),
        senders=senders,
    )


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
        return self.line_count > 0 and not self.problems


MAXIMUM_PROBLEMS_LISTED = 5


def verify_data_file(path: Path) -> FileVerification:
    """
    Checks that a data file has the format the upload expects.

    Every line must hold a JSON object (the brackets of a JSON list and the empty lines
    are fine), its keys must be the name of a ThingSpeak field (field1 to field8) and its
    values must be numbers. The file is not modified.

    Args:
        path: The data file.

    Returns:
        How many lines have data and what is wrong. At most MAXIMUM_PROBLEMS_LISTED
        problems are given.
    """
    result = FileVerification()
    keys_told: set[str] = set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        result.problems.append(f"No puedo leer el fichero: {error.strerror or error}.")
        return result

    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.strip() in JSON_LIST_LINES:
            continue
        json_object = extract_object(line)
        if json_object is None:
            result.problems.append(
                f"La línea {line_number} no tiene datos JSON. Mira si falta una "
                "coma, una comilla o una llave."
            )
            continue
        result.line_count += 1
        for key, value in json_object.items():
            if not is_field_key(key):
                if key not in keys_told:
                    keys_told.add(key)
                    result.problems.append(
                        f"La clave {key!r} no es un campo de ThingSpeak: tiene que "
                        "ser field1, field2... hasta field8."
                    )
                continue
            try:
                to_number(value)
            except ValueError:
                result.problems.append(
                    f"En la línea {line_number}, el valor de {key} no es un número."
                )

    if result.line_count == 0 and not result.problems:
        result.problems.append("El fichero no tiene ninguna línea con datos.")
    del result.problems[MAXIMUM_PROBLEMS_LISTED:]
    return result
