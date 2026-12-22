"""
Uploads the lines of a data file to ThingSpeak, one line per interval.

Both the command line (cli.py) and the window (gui.py) build their pipeline here. The
file has one JSON object per line, as the micro:bit of microbit-projects writes them:

    {"temperatura":21,"presion":1013,"humedad":50,"bateria":3.9}

Each ThingSpeak field is mapped to the name of a variable of the object, or to
UPLOAD_TIME, the time of the upload. User-facing messages are in Spanish: the users are
children of about 11 who follow the instructions of microbit-projects.
"""

import re
from collections.abc import Callable, Mapping
from pathlib import Path

import httpx

from microbit_projects_tools.builder import build_reader
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline, DataPipelineConfig
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.makecode_file import (
    MakeCodeFileReaderConfig,
    MakeCodeMeasurement,
)
from microbit_projects_tools.readers.sequence import SequenceReaderConfig
from microbit_projects_tools.readers.timestamp import TimestampReaderConfig
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.senders.thingspeak import (
    ThingSpeakSender,
    ThingSpeakSenderConfig,
)

UPLOAD_TIME = "(hora de subida)"
"""Variable name that stands for the time of the upload, in UTC (ISO 8601)."""

DEFAULT_INTERVAL_S = 20.0
MINIMUM_INTERVAL_S = 15.0
"""ThingSpeak, on a free account, drops updates that come faster than every 15 s."""

FIELD_NUMBERS = range(1, 9)
"""A ThingSpeak channel has fields 1 to 8."""

STATION_FIELDS: dict[int, str] = {
    1: UPLOAD_TIME,
    2: "temperatura",
    3: "presion",
    4: "humedad",
    5: "bateria",
}
"""The fields of the channel described in microbit-projects, stage 0."""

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
            "Pon en algún campo el nombre de una variable del fichero, por ejemplo "
            "temperatura."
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
) -> DataPipeline:
    """
    Builds the pipeline that uploads the lines of a data file to ThingSpeak.

    Each cycle reads the time and the next line of the file; an update is posted only
    if the line had one of the mapped variables, so nothing is posted once the file is
    used up. If the file grows, the new lines are uploaded too.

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

    Raises:
        UploadSettingsError: If the fields are wrong.
    """
    checked = check_fields(fields)
    variables = [name for name in checked.values() if name != UPLOAD_TIME]

    readers: list[ReaderAbstractConfig] = []
    if UPLOAD_TIME in checked.values():
        readers.append(TimestampReaderConfig(key=UPLOAD_TIME))
    readers.append(
        MakeCodeFileReaderConfig(
            file_path=file_path,
            measurements={name: MakeCodeMeasurement(key=name) for name in variables},
        )
    )
    reader = build_reader(SequenceReaderConfig.model_validate({"readers": readers}))

    senders: list[SenderAbstract] = [
        ThingSpeakSender(
            ThingSpeakSenderConfig(
                channel_id=channel_id,
                api_key=check_api_key(api_key),
                fields=checked,
                required_any_of=variables,
            ),
            transport=transport,
            on_entry=on_entry,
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
