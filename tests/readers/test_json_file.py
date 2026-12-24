import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import Data
from microbit_projects_tools.readers.json_file import (
    JsonFileReader,
    JsonFileReaderConfig,
    find_objects_of_json_list,
    load_objects_of_json_file,
)
from microbit_projects_tools.readers.json_objects import JsonFileFormatError

TWO_MEASUREMENTS_LIST = '[\n{"field2":21},\n{"field2":22}\n]\n'


def make_reader(path: Path) -> JsonFileReader:
    return JsonFileReader(JsonFileReaderConfig(file_path=path))


def read_next_values(reader: JsonFileReader) -> list[tuple[str, object]]:
    data: list[Data] = asyncio.run(reader.get())
    return [(item.key, item.value) for item in data]


@pytest.fixture
def json_file_path(tmp_path: Path) -> Path:
    path = tmp_path / "datos.json"
    path.write_text(TWO_MEASUREMENTS_LIST)
    return path


def test_reader_returns_the_values_of_one_object_per_call(
    json_file_path: Path,
) -> None:
    reader = make_reader(json_file_path)

    assert read_next_values(reader) == [("field2", 21)]
    assert read_next_values(reader) == [("field2", 22)]
    assert read_next_values(reader) == []


def test_reader_does_not_change_the_file(json_file_path: Path) -> None:
    reader = make_reader(json_file_path)
    read_next_values(reader)

    assert json_file_path.read_text() == TWO_MEASUREMENTS_LIST


def test_load_objects_of_json_file_returns_the_objects_of_a_list_on_one_line(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.json"
    path.write_text('[{"field2":21},{"field2":22}]')

    assert load_objects_of_json_file(path) == [{"field2": 21}, {"field2": 22}]


def test_load_objects_of_json_file_returns_an_empty_list_for_an_empty_list(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.json"
    path.write_text(" [ ] ")

    assert load_objects_of_json_file(path) == []


def test_load_objects_of_json_file_reads_a_file_with_a_byte_order_mark(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.json"
    path.write_bytes(b'\xef\xbb\xbf[{"field2":21}]')

    assert load_objects_of_json_file(path) == [{"field2": 21}]


def test_reader_reads_the_file_when_it_is_created(json_file_path: Path) -> None:
    reader = make_reader(json_file_path)
    json_file_path.unlink()

    assert read_next_values(reader) == [("field2", 21)]


def test_reader_does_not_follow_a_file_that_grows(json_file_path: Path) -> None:
    reader = make_reader(json_file_path)
    read_next_values(reader)
    read_next_values(reader)
    json_file_path.write_text('[{"field2":21},{"field2":22},{"field2":23}]')

    assert read_next_values(reader) == []


def test_reader_raises_when_the_file_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        make_reader(tmp_path / "no-existe.json")


@pytest.mark.parametrize(
    ("file_text", "line_number"),
    [
        pytest.param('[\n{"field2":21},\n{"field2":22},\n]\n', 3, id="trailing comma"),
        pytest.param('[\n{"field2": roto}\n]', 2, id="broken object"),
        pytest.param('[\n{""field2"":21}\n]', 2, id="doubled quotes"),
        pytest.param('[{"field2":21}]\nhola\n', 2, id="text after the list"),
        pytest.param('hola\n[{"field2":21}]', 1, id="text before the list"),
        pytest.param('{"field2":21}\n{"field2":22}\n', 2, id="objects in a row"),
        pytest.param("", 1, id="empty file"),
    ],
)
def test_reader_raises_with_the_line_number_when_the_file_is_not_valid_json(
    tmp_path: Path, file_text: str, line_number: int
) -> None:
    path = tmp_path / "datos.json"
    path.write_text(file_text)

    with pytest.raises(JsonFileFormatError) as error_info:
        make_reader(path)

    assert error_info.value.line_number == line_number


def test_reader_raises_when_the_file_holds_a_single_object_and_not_a_list(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.json"
    path.write_text('{"field2":21}')

    with pytest.raises(JsonFileFormatError, match="list of objects"):
        make_reader(path)


def test_find_objects_of_json_list_returns_the_items_of_a_list_of_objects() -> None:
    assert find_objects_of_json_list([{"a": 1}, {"b": 2}]) == [{"a": 1}, {"b": 2}]


def test_find_objects_of_json_list_raises_with_the_number_of_the_item_that_is_not_an_object() -> (
    None
):
    with pytest.raises(JsonFileFormatError, match="item 2"):
        find_objects_of_json_list([{"a": 1}, 5])


def test_config_reader_type_is_json_file(tmp_path: Path) -> None:
    assert JsonFileReaderConfig(file_path=tmp_path).reader_type == "json_file"


def test_config_rejects_an_unknown_field(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        JsonFileReaderConfig(file_path=tmp_path, fichero="x")  # type: ignore[call-arg]
