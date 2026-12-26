import logging

import httpx
import pytest

from microbit_projects_tools import messages
from microbit_projects_tools.line_errors import LineFormatError, LogModifiedError
from microbit_projects_tools.models.data import Data, DataError, DataFloat
from microbit_projects_tools.readers.line_readers.serial_port import SERIAL_PORT_KEY
from microbit_projects_tools.senders.thingspeak import SendReport, ThingSpeakError
from microbit_projects_tools.traffic import TrafficMeter


def record(
    msg: str, args: tuple[object, ...] = (), error: BaseException | None = None
) -> logging.LogRecord:
    exc_info = (type(error), error, None) if error else None
    return logging.LogRecord(
        "x",
        logging.WARNING,
        __file__,
        1,
        msg,
        args,
        exc_info,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (ThingSpeakError("0"), "Revisa la clave"),
        (httpx.ConnectError("sin red"), "¿Hay internet?"),
        (httpx.ReadTimeout("lento"), "tarda demasiado"),
    ],
)
def test_describe_error(error: BaseException, text: str) -> None:
    assert text in messages.describe_error(error)


def test_describe_http_status_error() -> None:
    request = httpx.Request("POST", "https://api.thingspeak.com/update")
    response = httpx.Response(500, request=request)
    error = httpx.HTTPStatusError("x", request=request, response=response)
    assert "(500)" in messages.describe_error(error)


def test_describe_record() -> None:
    assert "Revisa la clave" in str(
        messages.describe_record(record("Sender %s failed", ("X",), ThingSpeakError()))
    )
    assert (
        messages.describe_record(
            record("Cycle took %.3f s longer than interval_s", (1.0,))
        )
        is None
    )
    info = record("hola")
    info.levelno = logging.INFO
    assert messages.describe_record(info) is None


def test_describe_data_errors() -> None:
    data: list[Data] = [
        DataFloat(key="luz", value=1),
        DataError(key="ruido", value="not a number", error_type="ValueError"),
        DataError(key="json_file", value="No such file", error_type="OSError"),
        DataError(key="json_log", value="No such log", error_type="OSError"),
    ]
    assert messages.describe_data_errors(data) == [
        "El valor de ruido no es un número: me lo salto.",
        "No puedo leer el fichero: No such file",
        "No puedo leer el fichero: No such log",
    ]


def test_describe_entry() -> None:
    fields = {"field1": "1798101720", "field2": "21.0", "field3": "1013.5"}
    assert (
        messages.describe_entry("7", fields)
        == "Entrada 7 subida: field1=1798101720, field2=21, field3=1013.5"
    )


def test_format_bytes_uses_kilobytes_with_a_decimal_comma() -> None:
    assert messages.format_bytes(4900) == "4,90 KB"


def test_format_bytes_uses_megabytes_from_a_million_bytes() -> None:
    assert messages.format_bytes(2_500_000) == "2,500 MB"


def test_format_bytes_uses_bytes_below_a_thousand() -> None:
    assert messages.format_bytes(512) == "512 bytes"


def test_describe_report_tells_the_values_and_the_answer_of_the_server() -> None:
    report = SendReport(
        entry="7", fields={"field2": "21.0"}, status_code=200, scheme="https"
    )

    text = messages.describe_report(report)

    assert text == "Entrada 7 subida: field2=21 (HTTPS 200)"


def test_describe_report_tells_what_the_message_used_and_the_totals() -> None:
    report = SendReport(
        entry="1", fields={"field2": "21.0"}, status_code=200, scheme="https"
    )
    meter = TrafficMeter(sent_bytes=2000, received_bytes=3000, request_count=1)

    text = messages.describe_report(report, meter)

    assert "este mensaje ha gastado 5,00 KB" in text
    assert "media 5,00 KB por mensaje" in text
    assert "total 5,00 KB" in text


def test_describe_traffic_summary_tells_total_average_and_daily_use() -> None:
    meter = TrafficMeter(sent_bytes=4000, received_bytes=6000, request_count=2)

    lines = messages.describe_traffic_summary(meter, seconds_between_messages=60)

    assert lines[0] == "Mensajes enviados: 2."
    assert "0,0100 MB" in lines[1]
    assert lines[2] == "Consumo medio por mensaje: 5,00 KB."
    assert "cada 60 segundos: 7,20 MB" in lines[3]


def test_describe_traffic_summary_says_when_the_daily_use_is_not_known() -> None:
    meter = TrafficMeter(sent_bytes=100, request_count=1)

    lines = messages.describe_traffic_summary(meter, seconds_between_messages=None)

    assert "Consumo al día: aún no se puede calcular." in lines


def test_describe_data_errors_tells_that_the_port_cannot_be_read() -> None:
    error = DataError(key=SERIAL_PORT_KEY, value="x", error_type="SerialException")

    [text] = messages.describe_data_errors([error])

    assert "cierra MakeCode" in text


@pytest.mark.parametrize(
    ("error", "expected_start"),
    [
        (LineFormatError("x", 3), "La línea 3 no está bien escrita."),
        (LogModifiedError("x"), "Alguien ha cambiado la parte del fichero"),
        (PermissionError(13, "x"), "No puedo abrir el fichero"),
        (FileNotFoundError(2, "No such file"), "No puedo leer el fichero"),
    ],
)
def test_describe_file_error_tells_what_to_check(
    error: OSError | LineFormatError | LogModifiedError, expected_start: str
) -> None:
    assert messages.describe_file_error(error).startswith(expected_start)
