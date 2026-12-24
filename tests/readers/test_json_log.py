import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import Data
from microbit_projects_tools.readers.json_log import (
    JsonLogReader,
    JsonLogReaderConfig,
    load_objects_of_json_log,
    parse_json_object_of_line,
)
from microbit_projects_tools.readers.json_objects import JsonFileFormatError

TWO_MEASUREMENTS_LOG = '{"field2":21}\n{"field2":22}\n'


def make_reader(path: Path) -> JsonLogReader:
    return JsonLogReader(JsonLogReaderConfig(file_path=path))


def read_next_values(reader: JsonLogReader) -> list[tuple[str, object]]:
    data: list[Data] = asyncio.run(reader.get())
    return [(item.key, item.value) for item in data]


@pytest.fixture
def json_log_path(tmp_path: Path) -> Path:
    path = tmp_path / "datos.txt"
    path.write_text(TWO_MEASUREMENTS_LOG)
    return path


def test_reader_returns_the_values_of_one_line_per_call(json_log_path: Path) -> None:
    reader = make_reader(json_log_path)

    assert read_next_values(reader) == [("field2", 21)]
    assert read_next_values(reader) == [("field2", 22)]
    assert read_next_values(reader) == []


def test_reader_does_not_change_the_file(json_log_path: Path) -> None:
    reader = make_reader(json_log_path)
    read_next_values(reader)

    assert json_log_path.read_text() == TWO_MEASUREMENTS_LOG


def test_load_objects_of_json_log_ignores_empty_lines(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('\n{"field2":21}\n  \n\n{"field2":22}\n')

    assert load_objects_of_json_log(path) == [{"field2": 21}, {"field2": 22}]


def test_load_objects_of_json_log_reads_windows_line_endings_and_a_last_line_without_one(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b'{"field2":21}\r\n{"field2":22}')

    assert load_objects_of_json_log(path) == [{"field2": 21}, {"field2": 22}]


def test_load_objects_of_json_log_reads_a_file_with_a_byte_order_mark(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b'\xef\xbb\xbf{"field2":21}\n')

    assert load_objects_of_json_log(path) == [{"field2": 21}]


def test_load_objects_of_json_log_returns_an_empty_list_for_an_empty_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text("")

    assert load_objects_of_json_log(path) == []


def test_reader_reads_the_file_when_it_is_created(json_log_path: Path) -> None:
    reader = make_reader(json_log_path)
    json_log_path.unlink()

    assert read_next_values(reader) == [("field2", 21)]


def test_reader_does_not_follow_a_file_that_grows(json_log_path: Path) -> None:
    reader = make_reader(json_log_path)
    read_next_values(reader)
    read_next_values(reader)
    with json_log_path.open("a") as file:
        file.write('{"field2":23}\n')

    assert read_next_values(reader) == []


def test_reader_raises_when_the_file_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        make_reader(tmp_path / "no-existe.txt")


@pytest.mark.parametrize(
    ("file_text", "line_number"),
    [
        pytest.param('{"field2":21}\nhola\n', 2, id="text line"),
        pytest.param('{"field2": roto}\n', 1, id="broken object"),
        pytest.param('12.3 {"field2":21}\n', 1, id="text before the object"),
        pytest.param('{""field2"":21}\n', 1, id="doubled quotes"),
        pytest.param('{"field2":21},\n', 1, id="comma after the object"),
        pytest.param('{"field2":21}\n{"field2":22} x\n', 2, id="text after an object"),
        pytest.param('{"field2":21}{"field2":22}\n', 1, id="two objects in one line"),
        pytest.param('{"field2":21}\n{\n  "field2": 22\n}\n', 2, id="spread object"),
    ],
)
def test_reader_raises_with_the_line_number_when_a_line_is_not_a_json_object(
    tmp_path: Path, file_text: str, line_number: int
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(file_text)

    with pytest.raises(JsonFileFormatError) as error_info:
        make_reader(path)

    assert error_info.value.line_number == line_number


def test_reader_raises_when_a_line_is_a_list_and_not_an_object(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n[1, 2]\n')

    with pytest.raises(JsonFileFormatError, match="not an object") as error_info:
        make_reader(path)

    assert error_info.value.line_number == 2


def test_parse_json_object_of_line_returns_the_object_of_the_line() -> None:
    assert parse_json_object_of_line(' {"field2":21}\r', 7) == {"field2": 21}


def test_config_reader_type_is_json_log(tmp_path: Path) -> None:
    assert JsonLogReaderConfig(file_path=tmp_path).reader_type == "json_log"


def test_config_rejects_an_unknown_field(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        JsonLogReaderConfig(file_path=tmp_path, fichero="x")  # type: ignore[call-arg]
