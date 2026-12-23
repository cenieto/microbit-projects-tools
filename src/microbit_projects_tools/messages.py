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
from microbit_projects_tools.readers.serial_port import SERIAL_PORT_KEY
from microbit_projects_tools.senders.thingspeak import SendReport, ThingSpeakError
from microbit_projects_tools.traffic import (
    BYTES_PER_KILOBYTE,
    BYTES_PER_MEGABYTE,
    TrafficMeter,
)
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
        elif item.key == SERIAL_PORT_KEY:
            messages.append(
                "No puedo leer el puerto de la micro:bit. Comprueba el cable y cierra "
                "MakeCode en el navegador, que puede estar usándolo."
            )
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


def format_number(value: float, decimals: int) -> str:
    """
    Returns the number with a comma as the decimal separator, as in Spanish.
    """
    return f"{value:.{decimals}f}".replace(".", ",")


def format_bytes(byte_count: float) -> str:
    """
    Returns a size in bytes, KB or MB, whichever is easiest to read.

    1 KB are 1000 bytes and 1 MB are 1000000 bytes, as data plans count them.
    """
    if byte_count >= BYTES_PER_MEGABYTE:
        return f"{format_number(byte_count / BYTES_PER_MEGABYTE, 3)} MB"
    if byte_count >= BYTES_PER_KILOBYTE:
        return f"{format_number(byte_count / BYTES_PER_KILOBYTE, 2)} KB"
    return f"{byte_count:.0f} bytes"


def describe_report(
    report: SendReport, names: Mapping[int, str], meter: TrafficMeter | None = None
) -> str:
    """
    Returns the message for an update stored by ThingSpeak: the values, the answer
    of the server and, if a meter is given, what this message used and the totals.

    Args:
        report: What ThingSpeak answered.
        names: Maps each field number to its variable name.
        meter: Counts the bytes of the updates; this call takes the bytes used since
            the last one.
    """
    text = describe_entry(report.entry, report.fields, names)
    text += f" ({report.scheme.upper()} {report.status_code}"
    if meter is not None:
        used = meter.take_bytes_since_last_report()
        text += (
            f"; este mensaje ha gastado {format_bytes(used)}, "
            f"media {format_bytes(meter.average_bytes_per_request)} por mensaje, "
            f"total {format_bytes(meter.total_bytes)}"
        )
    return text + ")"


def describe_traffic_summary(
    meter: TrafficMeter, seconds_between_messages: float | None
) -> list[str]:
    """
    Returns the lines that tell how much data the messages used.

    Args:
        meter: The bytes counted, handshake included.
        seconds_between_messages: The seconds between two messages, to tell the use per
            day; None if it is not known yet.
    """
    total_text = (
        "Consumo total para enviarlos: "
        f"{format_number(meter.total_bytes / BYTES_PER_MEGABYTE, 4)} MB "
        f"({format_bytes(meter.total_bytes)})."
    )
    average_text = (
        f"Consumo medio por mensaje: {format_bytes(meter.average_bytes_per_request)}."
    )
    lines = [f"Mensajes enviados: {meter.request_count}.", total_text, average_text]
    if seconds_between_messages:
        daily = meter.estimate_daily_bytes(seconds_between_messages)
        lines.append(
            f"Consumo al día, enviando un mensaje cada {seconds_between_messages:g} "
            f"segundos: {format_number(daily / BYTES_PER_MEGABYTE, 2)} MB."
        )
    else:
        lines.append("Consumo al día: aún no se puede calcular.")
    lines.append(
        "Cuenta lo que pasa por la conexión, con el saludo inicial de cada envío "
        "(handshake)."
    )
    return lines
