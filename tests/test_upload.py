import asyncio
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from microbit_projects_tools.models.data import Data, DataFloat, DataString
from microbit_projects_tools.upload import (
    STATION_FIELDS,
    UPLOAD_TIME,
    UploadSettingsError,
    build_upload_pipeline,
    check_api_key,
    check_fields,
    check_file,
    check_interval,
    is_end_of_file,
)


class FakeThingSpeak:
    """Records the forms posted and answers with increasing entry numbers."""

    def __init__(self) -> None:
        self.forms: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        parsed = parse_qs(request.content.decode())
        self.forms.append({name: values[0] for name, values in parsed.items()})
        return httpx.Response(200, text=str(len(self.forms)))


def test_fields_are_mapped_to_the_variables_of_the_file(tmp_path: Path) -> None:
    path = tmp_path / "prueba.json"
    path.write_text('[\n{"luz":120,"ruido":3,"otra":1},\n{"luz":130,"ruido":4}\n]\n')
    server = FakeThingSpeak()
    entries: list[str] = []
    cycles: list[list[Data]] = []
    pipeline = build_upload_pipeline(
        api_key=" CLAVE ",
        file_path=path,
        fields={1: "ruido", 3: "luz", 7: UPLOAD_TIME, 8: ""},
        transport=httpx.MockTransport(server),
        on_entry=lambda entry, fields: entries.append(entry),
        on_data=cycles.append,
    )

    for _ in range(3):
        asyncio.run(pipeline.run_cycle())

    assert len(server.forms) == 2
    first = server.forms[0]
    assert first.pop("field7").endswith("+00:00")
    assert first == {"api_key": "CLAVE", "field1": "3.0", "field3": "120.0"}
    assert server.forms[1]["field3"] == "130.0"
    assert entries == ["1", "2"]
    assert [is_end_of_file(data) for data in cycles] == [False, False, True]


def test_station_fields_without_upload_time(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"temperatura":21,"presion":1013,"humedad":50,"bateria":3.9}\n')
    server = FakeThingSpeak()
    fields = {n: name for n, name in STATION_FIELDS.items() if name != UPLOAD_TIME}
    pipeline = build_upload_pipeline(
        api_key="K",
        file_path=path,
        fields=fields,
        transport=httpx.MockTransport(server),
    )

    asyncio.run(pipeline.run_cycle())

    assert server.forms == [
        {
            "api_key": "K",
            "field2": "21.0",
            "field3": "1013.0",
            "field4": "50.0",
            "field5": "3.9",
        }
    ]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({1: "temperatura", 2: "temperatura"}, "dos campos"),
        ({1: UPLOAD_TIME}, "algún campo"),
        ({1: "", 2: "  "}, "algún campo"),
        ({1: "presión"}, "sin tilde"),
        ({1: "mi dato"}, "sin espacios"),
        ({9: "temperatura"}, "del 1 al 8"),
    ],
)
def test_wrong_fields_are_refused(fields: dict[int, str], message: str) -> None:
    with pytest.raises(UploadSettingsError, match=message):
        check_fields(fields)


def test_check_fields_drops_the_empty_ones() -> None:
    assert check_fields({2: " presion ", 1: "", 5: UPLOAD_TIME}) == {
        2: "presion",
        5: UPLOAD_TIME,
    }


@pytest.mark.parametrize(
    ("text", "value"), [("20", 20.0), ("15", 15.0), ("17,5", 17.5)]
)
def test_check_interval(text: str, value: float) -> None:
    assert check_interval(text) == value


@pytest.mark.parametrize("text", ["", "abc", "14.9", "nan", "-20"])
def test_wrong_interval_is_refused(text: str) -> None:
    with pytest.raises(UploadSettingsError):
        check_interval(text)


@pytest.mark.parametrize("key", ["", "   ", "AB CD"])
def test_wrong_api_key_is_refused(key: str) -> None:
    with pytest.raises(UploadSettingsError):
        check_api_key(key)


def test_check_file(tmp_path: Path) -> None:
    path = tmp_path / "prueba.json"
    path.write_text("")
    assert check_file(str(path)) == path
    with pytest.raises(UploadSettingsError, match="Elige"):
        check_file("")
    with pytest.raises(UploadSettingsError, match="No encuentro"):
        check_file(tmp_path / "no-existe.json")


def test_is_end_of_file() -> None:
    time = DataString(key=UPLOAD_TIME, value="2026-12-22T10:00:00+00:00")
    assert is_end_of_file([])
    assert is_end_of_file([time])
    assert not is_end_of_file([time, DataFloat(key="luz", value=1)])
