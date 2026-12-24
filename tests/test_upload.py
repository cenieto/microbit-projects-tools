import asyncio
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from microbit_projects_tools.models.data import Data, DataFloat
from microbit_projects_tools.readers.json_file import JsonFileReaderConfig
from microbit_projects_tools.readers.json_log import JsonLogReaderConfig
from microbit_projects_tools.senders.thingspeak import SendReport
from microbit_projects_tools.upload import (
    DataFileKind,
    UploadSettingsError,
    build_reader_configuration_for_data_file,
    build_upload_pipeline,
    build_usb_pipeline,
    check_api_key,
    check_channel_id,
    check_file,
    check_interval,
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


def test_every_key_that_is_a_field_of_the_line_is_posted_to_that_field(
    tmp_path: Path,
) -> None:
    path = tmp_path / "prueba.json"
    path.write_text(
        '[\n{"field1":1798101720,"field3":120,"otra":1},\n{"field3":130.5}\n]\n'
    )
    server = FakeThingSpeak()
    entries: list[str] = []
    cycles: list[list[Data]] = []
    pipeline = build_upload_pipeline(
        api_key=" CLAVE ",
        file_path=path,
        file_kind="json_file",
        transport=httpx.MockTransport(server),
        on_entry=lambda entry, fields: entries.append(entry),
        on_data=cycles.append,
    )

    for _ in range(3):
        asyncio.run(pipeline.run_cycle())

    assert server.forms == [
        {"api_key": "CLAVE", "field1": "1798101720", "field3": "120"},
        {"api_key": "CLAVE", "field3": "130.5"},
    ]
    assert entries == ["1", "2"]
    assert [is_end_of_file(data) for data in cycles] == [False, False, True]


def test_whole_numbers_are_posted_without_decimals_and_the_others_as_they_are(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(
        '{"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}\n'
    )
    server = FakeThingSpeak()
    pipeline = build_upload_pipeline(
        api_key="K",
        file_path=path,
        file_kind="json_log",
        transport=httpx.MockTransport(server),
    )

    asyncio.run(pipeline.run_cycle())

    assert server.forms == [
        {
            "api_key": "K",
            "field1": "1798101720",
            "field2": "21",
            "field3": "1013",
            "field4": "50",
            "field5": "3.9",
        }
    ]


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


def test_is_end_of_file_when_the_cycle_has_no_data() -> None:
    assert is_end_of_file([])


def test_is_not_end_of_file_when_the_cycle_has_data() -> None:
    assert not is_end_of_file([DataFloat(key="field2", value=1)])


def write_lines(tmp_path: Path, text: str) -> Path:
    """Writes a data file with the text and returns its path."""
    path = tmp_path / "datos.json"
    path.write_text(text)
    return path


def test_verify_data_file_accepts_a_json_list_of_objects(tmp_path: Path) -> None:
    path = write_lines(
        tmp_path,
        '[\n{"field2":20,"field4":50},\n{"field2":21,"field4":51}\n]\n',
    )

    result = verify_data_file(path, "json_file")

    assert result.is_valid
    assert result.line_count == 2


def test_verify_data_file_accepts_one_object_per_line(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"field2":20}\n{"field2":21}\n')

    assert verify_data_file(path, "json_log").is_valid


def test_verify_data_file_reports_the_line_that_is_not_json(tmp_path: Path) -> None:
    path = write_lines(tmp_path, '{"field2":20}\n{field2:21}\n')

    result = verify_data_file(path, "json_log")

    assert not result.is_valid
    assert "línea 2" in result.problems[0]


def test_verify_data_file_reports_a_value_that_is_not_a_number(
    tmp_path: Path,
) -> None:
    path = write_lines(tmp_path, '{"field2":"mucha"}\n')

    result = verify_data_file(path, "json_log")

    assert "no es un número" in result.problems[0]


def test_verify_data_file_reports_a_key_that_is_not_a_field_only_once(
    tmp_path: Path,
) -> None:
    path = write_lines(tmp_path, '{"temperatura":20}\n{"temperatura":21}\n')

    result = verify_data_file(path, "json_log")

    assert len(result.problems) == 1
    assert "'temperatura' no es un campo" in result.problems[0]


@pytest.mark.parametrize("key", ["field0", "field9", "Field2", "field"])
def test_verify_data_file_refuses_the_keys_that_are_not_field1_to_field8(
    tmp_path: Path, key: str
) -> None:
    result = verify_data_file(write_lines(tmp_path, f'{{"{key}":1}}\n'), "json_log")

    assert not result.is_valid


def test_verify_data_file_reports_an_empty_file(tmp_path: Path) -> None:
    result = verify_data_file(write_lines(tmp_path, ""), "json_log")

    assert not result.is_valid


def test_verify_data_file_reports_a_file_that_cannot_be_read(tmp_path: Path) -> None:
    result = verify_data_file(tmp_path / "no-existe.json", "json_log")

    assert "No puedo leer" in result.problems[0]


def test_verify_data_file_does_not_modify_the_file(tmp_path: Path) -> None:
    text = '[\n{"field2":20},\n]\n'
    path = write_lines(tmp_path, text)

    verify_data_file(path, "json_file")

    assert path.read_text() == text


def test_check_channel_id_returns_the_number() -> None:
    assert check_channel_id(" 1234567 ") == 1234567


@pytest.mark.parametrize("text", ["", "abc", "0", "-3", "12.5"])
def test_check_channel_id_refuses_what_is_not_a_channel_number(text: str) -> None:
    with pytest.raises(UploadSettingsError):
        check_channel_id(text)


def test_build_usb_pipeline_refuses_an_empty_port() -> None:
    with pytest.raises(UploadSettingsError, match="puerto"):
        build_usb_pipeline(api_key="K", port=" ")


def test_file_pipeline_counts_the_bytes_with_the_meter_and_reports_the_status(
    tmp_path: Path,
) -> None:
    path = write_lines(tmp_path, '{"field2":20}\n')
    reports: list[SendReport] = []
    pipeline = build_upload_pipeline(
        api_key="K",
        file_path=path,
        file_kind="json_log",
        transport=httpx.MockTransport(FakeThingSpeak()),
        on_report=reports.append,
    )

    asyncio.run(pipeline.run_cycle())

    assert [(report.entry, report.status_code) for report in reports] == [("1", 200)]


@pytest.mark.parametrize(
    ("text", "file_kind"),
    [
        pytest.param('{""field2"":21}\n', "json_log", id="doubled quotes"),
        pytest.param('12.3 {"field2":21}\n', "json_log", id="text before the object"),
        pytest.param('{"field2":21},\n', "json_log", id="comma after the object"),
        pytest.param('[\n{"field2":21},\n]\n', "json_file", id="comma at the list end"),
        pytest.param(
            '{"field2":21}\n{"field2":22}\n',
            "json_file",
            id="a log read as a json file",
        ),
        pytest.param('[{"field2":21}]\n', "json_log", id="a json file read as a log"),
    ],
)
def test_verify_data_file_refuses_what_is_not_valid_json_and_tells_the_line(
    tmp_path: Path, text: str, file_kind: DataFileKind
) -> None:
    result = verify_data_file(write_lines(tmp_path, text), file_kind)

    assert not result.is_valid
    assert len(result.problems) == 1
    assert "no está bien escrita" in result.problems[0]
    assert "línea" in result.problems[0].lower()


def test_build_reader_configuration_for_data_file_gives_the_json_file_reader_for_a_json_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "prueba.json"

    assert build_reader_configuration_for_data_file(
        path, "json_file"
    ) == JsonFileReaderConfig(file_path=path)


def test_build_reader_configuration_for_data_file_gives_the_json_log_reader_for_a_json_log(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"

    assert build_reader_configuration_for_data_file(
        path, "json_log"
    ) == JsonLogReaderConfig(file_path=path)


def test_verify_data_file_says_that_the_file_is_not_well_written_when_the_list_has_no_line(
    tmp_path: Path,
) -> None:
    path = tmp_path / "prueba.json"
    path.write_text("[1, 2]")

    result = verify_data_file(path, "json_file")

    assert result.problems[0].startswith("El fichero no está bien escrito.")
