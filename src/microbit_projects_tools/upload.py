"""
Uploads the lines of a data file to ThingSpeak, one line per interval.

Both the command line (cli.py) and the window (gui.py) build their pipeline here. The
file has one JSON object per line, as the micro:bit of microbit-projects writes them:

    {"field1":"2026-12-24T09:42:00","field2":21,"field3":1013,"field4":50,"field5":3.9}

The key of each value is the number of the ThingSpeak field it goes to, so the line has
the same format in every stage of microbit-projects. Field 1 is the real time of the
measurement, as text in ISO 8601 (2026-12-24T09:42:00), which the micro:bit program writes into the line
like the other values.
Each ThingSpeak field is mapped to the name of a key of the object, or to UPLOAD_TIME,
the time of the upload, which the program can add instead. User-facing messages are in Spanish: the users are
children of about 11 who follow the instructions of microbit-projects.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from microbit_projects_tools.builder import build_reader
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline, DataPipelineConfig
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.makecode_file import (
    JSON_LIST_LINES,
    MakeCodeFileReaderConfig,
    MakeCodeMeasurement,
    extract_object,
    to_number,
)
from microbit_projects_tools.readers.sequence import SequenceReaderConfig
from microbit_projects_tools.readers.serial_port import SerialPortReaderConfig
from microbit_projects_tools.readers.timestamp import TimestampReaderConfig
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.senders.thingspeak import (
    SendReport,
    ThingSpeakSender,
    ThingSpeakSenderConfig,
)
from microbit_projects_tools.traffic import TrafficMeter

UPLOAD_TIME = "(hora de subida)"
"""Variable name that stands for the time of the upload, in UTC (ISO 8601)."""

USB_READ_INTERVAL_S = 1.0
"""How often the USB mode looks at the port; an update is posted only if a line came."""

DEFAULT_INTERVAL_S = 20.0
MINIMUM_INTERVAL_S = 15.0
"""ThingSpeak, on a free account, drops updates that come faster than every 15 s."""

FIELD_NUMBERS = range(1, 9)
"""A ThingSpeak channel has fields 1 to 8."""

STATION_FIELDS: dict[int, str] = {
    1: "field1",
    2: "field2",
    3: "field3",
    4: "field4",
    5: "field5",
}
"""The fields of the channel described in microbit-projects, stage 0: each one reads the
key of the line that has its own number. Field 1 is the time of the measurement, which
comes in the line like the rest."""

STATION_LABELS: dict[int, str] = {
    1: "hora",
    2: "temperatura",
    3: "presion",
    4: "humedad",
    5: "bateria",
}
"""What each field of the station holds, to tell the user instead of "field2"."""

TEXT_VARIABLES = frozenset({"field1"})
"""The variables of the station that are text, not numbers: the time of the measurement."""

VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
"""What a variable name may look like: letters without accents, digits and _."""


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


def check_fields(fields: Mapping[int, str]) -> dict[int, str]:
    """
    Returns the mapping of field numbers to variable names, without the empty ones.

    Raises:
        UploadSettingsError: If a field number is not 1-8, a name is not valid or is
            used twice, or no field has a variable of the file.
    """
    checked: dict[int, str] = {}
    for number, raw_name in sorted(fields.items()):
        name = raw_name.strip()
        if not name:
            continue
        if number not in FIELD_NUMBERS:
            raise UploadSettingsError(f"El campo {number} no existe: van del 1 al 8.")
        if name != UPLOAD_TIME and not VARIABLE_NAME.fullmatch(name):
            raise UploadSettingsError(
                f"Field {number}: {name!r} no vale como nombre de variable. Usa solo "
                "letras sin tilde, números y _, sin espacios."
            )
        if name in checked.values():
            raise UploadSettingsError(f"La variable {name!r} está en dos campos.")
        checked[number] = name
    if not any(name != UPLOAD_TIME for name in checked.values()):
        raise UploadSettingsError(
            "Pon en algún campo el nombre de una clave del fichero, por ejemplo field2."
        )
    return checked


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
    fields: Mapping[int, str],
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

    Each cycle reads the time and the next line of the file; an update is posted only
    if the line had one of the mapped variables, so nothing is posted once the file is
    used up. If the file grows, the new lines are uploaded too. The file is not
    modified.

    Args:
        api_key: The write API key of the channel.
        file_path: The file with one JSON object per line.
        fields: Maps each ThingSpeak field number to a variable name of the objects, or
            to UPLOAD_TIME; it is checked with check_fields.
        interval_s: Seconds between two uploads.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
        on_entry: Called after each stored update with its entry number and fields.
        on_data: Called with the data of each cycle, uploaded or not; an empty list
            (or only the time) means that the file has no new line.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates, handshake included.

    Raises:
        UploadSettingsError: If the fields are wrong.
    """
    checked = check_fields(fields)
    variables = [name for name in checked.values() if name != UPLOAD_TIME]
    source = MakeCodeFileReaderConfig(
        file_path=file_path,
        measurements={
            name: MakeCodeMeasurement(key=name, is_text=name in TEXT_VARIABLES)
            for name in variables
        },
    )
    return assemble_pipeline(
        source=source,
        api_key=api_key,
        checked_fields=checked,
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
    fields: Mapping[int, str],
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
        fields: Maps each ThingSpeak field number to a variable name of the lines, or
            to UPLOAD_TIME; it is checked with check_fields.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
        on_entry: Called after each stored update with its entry number and fields.
        on_data: Called with the data of each cycle, uploaded or not.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates, handshake included.

    Raises:
        UploadSettingsError: If the fields or the port are wrong.
    """
    if not port.strip():
        raise UploadSettingsError("Elige el puerto de la micro:bit, por ejemplo COM3.")
    checked = check_fields(fields)
    variables = [name for name in checked.values() if name != UPLOAD_TIME]
    source = SerialPortReaderConfig(
        port=port.strip(),
        measurements={
            name: MakeCodeMeasurement(key=name, is_text=name in TEXT_VARIABLES)
            for name in variables
        },
    )
    return assemble_pipeline(
        source=source,
        api_key=api_key,
        checked_fields=checked,
        interval_s=USB_READ_INTERVAL_S,
        channel_id=channel_id,
        transport=transport,
        on_entry=on_entry,
        on_data=on_data,
        on_report=on_report,
        meter=meter,
    )


def assemble_pipeline(
    source: ReaderAbstractConfig,
    api_key: str,
    checked_fields: dict[int, str],
    interval_s: float,
    channel_id: int | None,
    transport: httpx.AsyncBaseTransport | None,
    on_entry: Callable[[str, dict[str, str]], None] | None,
    on_data: Callable[[list[Data]], None] | None,
    on_report: Callable[[SendReport], None] | None,
    meter: TrafficMeter | None,
) -> DataPipeline:
    """
    Puts together the time, a source of measurements and the ThingSpeak sender.

    Args:
        source: The reader of the measurements: a file or a serial port.
        api_key: The write API key of the channel.
        checked_fields: The result of check_fields.
        interval_s: Seconds between two cycles.
        channel_id: The ThingSpeak channel, only for the logs.
        transport: HTTP transport for ThingSpeak.
        on_entry: Called after each stored update.
        on_data: Called with the data of each cycle.
        on_report: Called after each stored update with the answer of ThingSpeak.
        meter: Counts the bytes of the updates.
    """
    variables = [name for name in checked_fields.values() if name != UPLOAD_TIME]

    readers: list[ReaderAbstractConfig] = []
    if UPLOAD_TIME in checked_fields.values():
        readers.append(TimestampReaderConfig(key=UPLOAD_TIME))
    readers.append(source)
    reader = build_reader(SequenceReaderConfig.model_validate({"readers": readers}))

    senders: list[SenderAbstract] = [
        ThingSpeakSender(
            ThingSpeakSenderConfig(
                channel_id=channel_id,
                api_key=check_api_key(api_key),
                fields=checked_fields,
                required_any_of=variables,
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
        reader=reader,
        senders=senders,
    )


def is_end_of_file(data: list[Data]) -> bool:
    """
    Tells whether the data of a cycle has nothing from the file, only the time: there
    is no new line with a mapped variable.
    """
    return all(item.key == UPLOAD_TIME for item in data)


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


def verify_data_file(path: Path, variables: list[str]) -> FileVerification:
    """
    Checks that a data file has the format the upload expects.

    Every line must hold a JSON object (the brackets of a JSON list and the empty lines
    are fine), the values of the variables must be numbers (but the time, which is text), and every variable must
    appear in some line. The file is not modified.

    Args:
        path: The data file.
        variables: The names of the variables that will be uploaded.

    Returns:
        How many lines have data and what is wrong. At most MAXIMUM_PROBLEMS_LISTED
        problems are given.
    """
    result = FileVerification()
    found: set[str] = set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        result.problems.append(f"No puedo leer el fichero: {error.strerror or error}.")
        return result

    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.strip() in JSON_LIST_LINES:
            continue
        measurements = extract_object(line)
        if measurements is None:
            result.problems.append(
                f"La línea {line_number} no tiene datos JSON. Mira si falta una "
                "coma, una comilla o una llave."
            )
            continue
        result.line_count += 1
        for name in variables:
            if name not in measurements:
                continue
            found.add(name)
            if name in TEXT_VARIABLES:
                continue
            try:
                to_number(measurements[name])
            except ValueError:
                result.problems.append(
                    f"En la línea {line_number}, el valor de {name} no es un número."
                )

    if result.line_count == 0 and not result.problems:
        result.problems.append("El fichero no tiene ninguna línea con datos.")
    has_lines_with_data = result.line_count > 0
    for name in variables:
        is_missing_everywhere = name not in found
        if has_lines_with_data and is_missing_everywhere:
            result.problems.append(f"Ninguna línea tiene la variable {name}.")
    del result.problems[MAXIMUM_PROBLEMS_LISTED:]
    return result


def field_labels(fields: Mapping[int, str]) -> dict[int, str]:
    """
    Returns what to call each field when telling the user: its label in the station
    (temperatura, presion...) if it reads the key of its own number, or else the name of
    the key.
    """
    labels: dict[int, str] = {}
    for number, name in fields.items():
        is_station_key = name == f"field{number}"
        labels[number] = STATION_LABELS.get(number, name) if is_station_key else name
    return labels
