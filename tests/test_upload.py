import asyncio
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from microbit_projects_tools.models.data import Data, DataFloat, DataString
from microbit_projects_tools.senders.thingspeak import SendReport
from microbit_projects_tools.upload import (
    STATION_FIELDS,
    UPLOAD_TIME,
    UploadSettingsError,
    build_upload_pipeline,
    build_usb_pipeline,
    check_api_key,
    check_channel_id,
    check_fields,
    check_file,
    check_interval,
    field_labels,
    is_end_of_file,
    verify_data_file,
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
    path.write_text('{"field2":21,"field3":1013,"field4":50,"field5":3.9}\n')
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


def write_lines(tmp_path: Path, text: str) -> Path:
    """Writes a data file with the text and returns its path."""
    path = tmp_path / "datos.json"
    path.write_text(text)
    return path


def test_verify_data_file_accepts_a_json_list_of_objects(tmp_path: Path) -> None:
    path = write_lines(
        tmp_path,
        '[\n{"temperatura":20,"humedad":50},\n{"temperatura":21,"humedad":51}\n]\n',
    )

    result = verify_data_file(path, ["temperatura", "humedad"])

    assert result.is_valid
    assert result.line_count == 2


def test_verify_data_file_accepts_one_object_per_line(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"temperatura":20}\n{"temperatura":21}\n')

    assert verify_data_file(path, ["temperatura"]).is_valid


def test_verify_data_file_reports_the_line_that_is_not_json(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"temperatura":20}\n{temperatura:21}\n')

    result = verify_data_file(path, ["temperatura"])

    assert not result.is_valid
    assert "línea 2" in result.problems[0]


def test_verify_data_file_reports_a_value_that_is_not_a_number(
    tmp_path: Path,
) -> None:
    path = write_lines(tmp_path, '{"temperatura":"mucha"}\n')

    result = verify_data_file(path, ["temperatura"])

    assert "no es un número" in result.problems[0]


def test_verify_data_file_reports_a_variable_that_no_line_has(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"temperatura":20}\n')

    result = verify_data_file(path, ["temperatura", "humedad"])

    assert result.problems == ["Ninguna línea tiene la variable humedad."]


def test_verify_data_file_reports_an_empty_file(tmp_path: Path) -> None:
    result = verify_data_file(write_lines(tmp_path, ""), ["temperatura"])

    assert not result.is_valid


def test_verify_data_file_reports_a_file_that_cannot_be_read(tmp_path: Path) -> None:
    result = verify_data_file(tmp_path / "no-existe.json", ["temperatura"])

    assert "No puedo leer" in result.problems[0]


def test_verify_data_file_does_not_modify_the_file(tmp_path: Path) -> None:
    text = '[\n{"temperatura":20},\n]\n'
    path = write_lines(tmp_path, text)

    verify_data_file(path, ["temperatura"])

    assert path.read_text() == text


def test_check_channel_id_returns_the_number() -> None:
    assert check_channel_id(" 1234567 ") == 1234567


@pytest.mark.parametrize("text", ["", "abc", "0", "-3", "12.5"])
def test_check_channel_id_refuses_what_is_not_a_channel_number(text: str) -> None:
    with pytest.raises(UploadSettingsError):
        check_channel_id(text)


def test_build_usb_pipeline_refuses_an_empty_port() -> None:
    with pytest.raises(UploadSettingsError, match="puerto"):
        build_usb_pipeline(api_key="K", port=" ", fields=STATION_FIELDS)


def test_file_pipeline_counts_the_bytes_with_the_meter_and_reports_the_status(
    tmp_path: Path,
) -> None:
    path = write_lines(tmp_path, '{"temperatura":20}\n')
    reports: list[SendReport] = []
    pipeline = build_upload_pipeline(
        api_key="K",
        file_path=path,
        fields={2: "temperatura"},
        transport=httpx.MockTransport(FakeThingSpeak()),
        on_report=reports.append,
    )

    asyncio.run(pipeline.run_cycle())

    assert [(report.entry, report.status_code) for report in reports] == [("1", 200)]


def test_station_fields_read_the_key_with_the_number_of_each_field() -> None:
    assert STATION_FIELDS == {
        1: "field1",
        2: "field2",
        3: "field3",
        4: "field4",
        5: "field5",
    }


def test_field_labels_name_what_each_field_of_the_station_measures() -> None:
    labels = field_labels(STATION_FIELDS)

    assert [labels[number] for number in (1, 2, 3, 4, 5)] == [
        "hora",
        "temperatura",
        "presion",
        "humedad",
        "bateria",
    ]


def test_field_labels_keep_the_name_of_a_key_that_is_not_the_one_of_its_field() -> None:
    assert field_labels({2: "luz"}) == {2: "luz"}


def test_verify_data_file_accepts_text_in_the_time_field(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"field1":"2026-12-24T09:42:00","field2":21}\n')

    result = verify_data_file(path, ["field1", "field2"])

    assert result.is_valid


def test_build_upload_pipeline_sends_the_time_field_as_text(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"field1":"2026-12-24T09:42:00","field2":21}\n')
    server = FakeThingSpeak()
    pipeline = build_upload_pipeline(
        api_key="CLAVE",
        file_path=path,
        fields={1: "field1", 2: "field2"},
        transport=httpx.MockTransport(server),
    )

    asyncio.run(pipeline.run_cycle())

    assert server.forms[0]["field1"] == "2026-12-24T09:42:00"
