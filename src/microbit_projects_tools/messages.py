"""
Turns what happens during an upload into short messages, in Spanish, for the window.

The users are children of about 11: the messages say what went wrong and what to check,
without the technical details of the logs.
"""

import logging
from collections.abc import Mapping
from typing import cast

import httpx

from microbit_projects_tools.line_errors import (
    LineFormatError,
    LogModifiedError,
    UnfinishedLastLineError,
)
from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.readers.line_readers.serial_port import SERIAL_PORT_KEY
from microbit_projects_tools.senders.thingspeak import SendReport, ThingSpeakError
from microbit_projects_tools.traffic import (
    BYTES_PER_KILOBYTE,
    BYTES_PER_MEGABYTE,
    TrafficMeter,
)

FILE_READER_KEYS = ("json_file", "json_log")
"""Keys of the DataError given when the data file cannot be read."""


def describe_error(error: BaseException) -> str:
    """
    Returns what to tell the user when an upload to ThingSpeak fails.
    """
    is_write_rejected_by_thingspeak = isinstance(error, ThingSpeakError)
    is_http_status_error = isinstance(error, httpx.HTTPStatusError)
    is_timeout = isinstance(error, httpx.TimeoutException)
    is_transport_error = isinstance(error, httpx.TransportError)
    if is_write_rejected_by_thingspeak:
        return (
            "ThingSpeak no ha guardado los datos. Revisa la clave de escritura: tiene "
            "que ser la Write API Key del canal."
        )
    if is_http_status_error:
        status_code = cast(httpx.HTTPStatusError, error).response.status_code
        return (
            f"ThingSpeak ha contestado con un error ({status_code}). "
            "Prueba otra vez dentro de un rato."
        )
    if is_timeout:
        return "ThingSpeak tarda demasiado en contestar. ¿Va bien internet?"
    if is_transport_error:
        return "No puedo conectar con ThingSpeak. ¿Hay internet?"
    return f"Ha fallado el envío: {error}"


def describe_record(record: logging.LogRecord) -> str | None:
    """
    Returns what to tell the user about a log record, or None to say nothing.
    """
    message_text = str(record.msg)
    is_below_warning = record.levelno < logging.WARNING
    exception_of_record = record.exc_info[1] if record.exc_info else None
    has_exception = exception_of_record is not None
    is_cycle_overrun = "longer than interval_s" in message_text
    if is_below_warning:
        return None
    if has_exception:
        return describe_error(cast(BaseException, exception_of_record))
    if is_cycle_overrun:
        return None
    return record.getMessage()


def describe_data_errors(data: list[Data]) -> list[str]:
    """
    Returns a message for each value of the file that could not be read.
    """
    errors = [item for item in data if isinstance(item, DataError)]
    return [describe_data_error(error) for error in errors]


def describe_data_error(error: DataError) -> str:
    """
    Returns the message for one value of the file or the port that could not be read.
    """
    is_file_unreadable = error.key in FILE_READER_KEYS
    is_port_unreadable = error.key == SERIAL_PORT_KEY
    if is_file_unreadable:
        return f"No puedo leer el fichero: {error.value}"
    if is_port_unreadable:
        return (
            "No puedo leer el puerto de la micro:bit. Comprueba el cable y cierra "
            "MakeCode en el navegador, que puede estar usándolo."
        )
    return f"El valor de {error.key} no es un número: me lo salto."


def describe_file_error(error: OSError | LineFormatError | LogModifiedError) -> str:
    """
    Returns what to tell the user when a data file cannot be read or is wrong.

    Args:
        error: What the reader of the file found.
    """
    is_line_wrong = isinstance(error, LineFormatError)
    is_log_modified = isinstance(error, LogModifiedError)
    is_file_probably_in_use = isinstance(error, PermissionError | BlockingIOError)
    if is_line_wrong:
        return describe_line_format_error(cast(LineFormatError, error))
    if is_log_modified:
        return (
            "Alguien ha cambiado la parte del fichero que ya estaba leída. Solo se "
            "pueden añadir líneas al final. Vuelve a empezar."
        )
    if is_file_probably_in_use:
        return (
            "No puedo abrir el fichero: puede que otro programa lo esté usando. "
            "Ciérralo y vuelve a intentarlo."
        )
    return f"No puedo leer el fichero: {cast(OSError, error).strerror or error}."


def describe_line_format_error(error: LineFormatError) -> str:
    """
    Returns what to tell the user when a line of a data file is not well written.

    Args:
        error: What is wrong, with the number of the line.
    """
    is_last_line_unfinished = isinstance(error, UnfinishedLastLineError)
    if is_last_line_unfinished:
        return (
            f"La línea {error.line_number}, la última, no está terminada. Pulsa Intro "
            "al final de esa línea y guarda el fichero."
        )
    return (
        f"La línea {error.line_number} no está bien escrita. Mira si falta una coma, "
        "una comilla o una llave, o si sobra alguna (por ejemplo comillas repetidas o "
        "una coma al final)."
    )


def describe_entry(entry: str, fields: Mapping[str, str]) -> str:
    """
    Returns the message for an update stored by ThingSpeak, with the value of each field.

    Args:
        entry: The entry number ThingSpeak gave the update.
        fields: The fields sent, e.g. {"field2": "21.0"}.
    """
    field_descriptions = [
        f"{field_name}={short_number(field_value)}"
        for field_name, field_value in fields.items()
    ]
    return f"Entrada {entry} subida: " + ", ".join(field_descriptions)


def short_number(value: str) -> str:
    """
    Returns a number without needless decimals, e.g. "21" for "21.0"; other text as is.
    Whole numbers are not changed, however long: a Unix timestamp stays 1798101720.
    """
    try:
        number = float(value)
    except ValueError:
        return value
    is_whole_number = number.is_integer()
    if is_whole_number:
        return f"{number:.15g}"
    return f"{number:g}"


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
    is_megabyte_or_more = byte_count >= BYTES_PER_MEGABYTE
    is_kilobyte_or_more = byte_count >= BYTES_PER_KILOBYTE
    if is_megabyte_or_more:
        return f"{format_number(byte_count / BYTES_PER_MEGABYTE, 3)} MB"
    if is_kilobyte_or_more:
        return f"{format_number(byte_count / BYTES_PER_KILOBYTE, 2)} KB"
    return f"{byte_count:.0f} bytes"


def describe_report(report: SendReport, meter: TrafficMeter | None = None) -> str:
    """
    Returns the message for an update stored by ThingSpeak: the values, the answer
    of the server and, if a meter is given, what this message used and the totals.

    Args:
        report: What ThingSpeak answered.
        meter: Counts the bytes of the updates; this call takes the bytes used since
            the last one.
    """
    text = describe_entry(report.entry, report.fields)
    text += f" ({report.scheme.upper()} {report.status_code}"
    has_meter = meter is not None
    if has_meter:
        text += describe_bytes_used_by_message(cast(TrafficMeter, meter))
    return text + ")"


def describe_bytes_used_by_message(meter: TrafficMeter) -> str:
    """
    Returns what the last message used, the average and the total, to go inside the
    parentheses of the message of an update.

    Args:
        meter: Counts the bytes; this call takes the bytes used since the last one.
    """
    bytes_used_by_message = meter.take_bytes_since_last_report()
    return (
        f"; este mensaje ha gastado {format_bytes(bytes_used_by_message)}, "
        f"media {format_bytes(meter.average_bytes_per_request)} por mensaje, "
        f"total {format_bytes(meter.total_bytes)}"
    )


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
    lines.append(describe_daily_traffic(meter, seconds_between_messages))
    lines.append(
        "Cuenta lo que pasa por la conexión, con el saludo inicial de cada envío "
        "(handshake)."
    )
    return lines


def describe_daily_traffic(
    meter: TrafficMeter, seconds_between_messages: float | None
) -> str:
    """
    Returns the line that tells how much data the messages use in a day.

    Args:
        meter: The bytes counted, handshake included.
        seconds_between_messages: The seconds between two messages; None if it is not
            known yet.
    """
    is_interval_known = bool(seconds_between_messages)
    if is_interval_known:
        daily_bytes = meter.estimate_daily_bytes(cast(float, seconds_between_messages))
        return (
            f"Consumo al día, enviando un mensaje cada {seconds_between_messages:g} "
            f"segundos: {format_number(daily_bytes / BYTES_PER_MEGABYTE, 2)} MB."
        )
    return "Consumo al día: aún no se puede calcular."
