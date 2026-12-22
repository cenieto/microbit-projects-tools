"""
Turns what happens during an upload into short messages, in Spanish, for the window.

The users are children of about 11: the messages say what went wrong and what to check,
without the technical details of the logs.
"""

import logging
from collections.abc import Mapping

import httpx

from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.readers.makecode_file import SKIPPED_LINE_MESSAGE
from microbit_projects_tools.senders.thingspeak import ThingSpeakError
from microbit_projects_tools.upload import UPLOAD_TIME

FILE_READER_KEY = "makecode_file"
"""Key of the DataError given when the data file cannot be read."""


def describe_error(error: BaseException) -> str:
    """
    Returns what to tell the user when an upload to ThingSpeak fails.
    """
    if isinstance(error, ThingSpeakError):
        return (
            "ThingSpeak no ha guardado los datos. Revisa la clave de escritura: tiene "
            "que ser la Write API Key del canal."
        )
    if isinstance(error, httpx.HTTPStatusError):
        return (
            f"ThingSpeak ha contestado con un error ({error.response.status_code}). "
            "Prueba otra vez dentro de un rato."
        )
    if isinstance(error, httpx.TimeoutException):
        return "ThingSpeak tarda demasiado en contestar. ¿Va bien internet?"
    if isinstance(error, httpx.TransportError):
        return "No puedo conectar con ThingSpeak. ¿Hay internet?"
    return f"Ha fallado el envío: {error}"


def describe_record(record: logging.LogRecord) -> str | None:
    """
    Returns what to tell the user about a log record, or None to say nothing.
    """
    if record.levelno < logging.WARNING:
        return None
    if record.exc_info and record.exc_info[1] is not None:
        return describe_error(record.exc_info[1])
    if record.msg == SKIPPED_LINE_MESSAGE and isinstance(record.args, tuple):
        line_number = record.args[1]
        return f"La línea {line_number} del fichero no tiene datos JSON: me la salto."
    if "got shorter" in str(record.msg):
        return "El fichero ha cambiado: lo leo otra vez desde el principio."
    if "longer than interval_s" in str(record.msg):
        return None
    return record.getMessage()


def describe_data_errors(data: list[Data]) -> list[str]:
    """
    Returns a message for each value of the file that could not be read.
    """
    messages: list[str] = []
    for item in data:
        if not isinstance(item, DataError):
            continue
        if item.key == FILE_READER_KEY:
            messages.append(f"No puedo leer el fichero: {item.value}")
        elif item.key != UPLOAD_TIME:
            messages.append(f"El valor de {item.key} no es un número: me lo salto.")
    return messages


def describe_entry(
    entry: str, fields: Mapping[str, str], names: Mapping[int, str]
) -> str:
    """
    Returns the message for an update stored by ThingSpeak, with the name of each value.

    Args:
        entry: The entry number ThingSpeak gave the update.
        fields: The fields sent, e.g. {"field2": "21.0"}.
        names: Maps each field number to its variable name.
    """
    parts = []
    for field, value in fields.items():
        number = int(field.removeprefix("field"))
        name = names.get(number, field)
        if name != UPLOAD_TIME:
            parts.append(f"{name}={short_number(value)}")
    return f"Entrada {entry} subida: " + ", ".join(parts)


def short_number(value: str) -> str:
    """
    Returns a number without needless decimals, e.g. "21" for "21.0"; other text as is.
    """
    try:
        return f"{float(value):g}"
    except ValueError:
        return value
