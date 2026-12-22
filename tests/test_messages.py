import logging

import httpx
import pytest

from microbit_projects_tools import messages
from microbit_projects_tools.models.data import Data, DataError, DataFloat
from microbit_projects_tools.readers.makecode_file import SKIPPED_LINE_MESSAGE
from microbit_projects_tools.senders.thingspeak import ThingSpeakError
from microbit_projects_tools.upload import UPLOAD_TIME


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
    assert messages.describe_record(
        record(SKIPPED_LINE_MESSAGE, ("datos.txt", 4, "hola"))
    ) == ("La línea 4 del fichero no tiene datos JSON: me la salto.")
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
        DataError(key="makecode_file", value="No such file", error_type="OSError"),
    ]
    assert messages.describe_data_errors(data) == [
        "El valor de ruido no es un número: me lo salto.",
        "No puedo leer el fichero: No such file",
    ]


def test_describe_entry() -> None:
    names = {1: UPLOAD_TIME, 2: "temperatura", 3: "presion"}
    fields = {
        "field1": "2026-12-22T10:00:00+00:00",
        "field2": "21.0",
        "field3": "1013.5",
    }
    assert (
        messages.describe_entry("7", fields, names)
        == "Entrada 7 subida: temperatura=21, presion=1013.5"
    )
