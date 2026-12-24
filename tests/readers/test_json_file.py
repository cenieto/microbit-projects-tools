import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInteger,
    DataString,
)
from microbit_projects_tools.readers.json_file import (
    JsonFileFormatError,
    JsonFileReader,
    JsonFileReaderConfig,
    insert_commas_between_objects,
    json_object_to_data_dictionaries,
    load_json_objects,
    parse_json_object,
)

LINE = '{"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}'


def make_reader(path: Path) -> JsonFileReader:
    return JsonFileReader(JsonFileReaderConfig(file_path=path))


def read(reader: JsonFileReader) -> list[Data]:
    return asyncio.run(reader.get())


def values(data: list[Data]) -> list[tuple[str, object]]:
    return [(item.key, item.value) for item in data]


def test_returns_one_data_per_key_of_the_line(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(LINE + "\n")

    data = read(make_reader(path))

    assert values(data) == [
        ("field1", 1798101720),
        ("field2", 21),
        ("field3", 1013),
        ("field4", 50),
        ("field5", 3.9),
    ]


def test_whole_numbers_are_data_integer_and_the_others_data_float(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(LINE + "\n")

    data = read(make_reader(path))

    assert [type(item) for item in data] == [
        DataInteger,
        DataInteger,
        DataInteger,
        DataInteger,
        DataFloat,
    ]


def test_keys_are_returned_as_they_are_written_with_any_name(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"viento":3,"field4":40.5}\n')

    assert values(read(make_reader(path))) == [("viento", 3), ("field4", 40.5)]


def test_returns_one_line_per_call_without_changing_the_file(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    content = '{"field2":21}\n{"field2":22}\n'
    path.write_text(content)
    reader = make_reader(path)

    assert values(read(reader)) == [("field2", 21)]
    assert values(read(reader)) == [("field2", 22)]
    assert read(reader) == []
    assert path.read_text() == content


def test_empty_lines_between_objects_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('\n{"field2":21}\n\n{"field2":22}\n')
    reader = make_reader(path)

    assert values(read(reader)) == [("field2", 21)]
    assert values(read(reader)) == [("field2", 22)]


def test_crlf_and_last_line_without_newline(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b'{"field2":21}\r\n{"field2":22}')
    reader = make_reader(path)

    assert values(read(reader)) == [("field2", 21)]
    assert values(read(reader)) == [("field2", 22)]
    assert read(reader) == []


def test_file_with_a_byte_order_mark_is_read(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b'\xef\xbb\xbf{"field2":21}\n')

    assert values(read(make_reader(path))) == [("field2", 21)]


def test_file_is_read_once_and_a_growing_file_is_not_followed(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    reader = make_reader(path)
    read(reader)
    with path.open("a") as file:
        file.write('{"field2":22}\n')

    assert read(reader) == []


@pytest.mark.parametrize(
    ("text", "line_number"),
    [
        pytest.param('{"field2":21}\nhola\n', 2, id="text line"),
        pytest.param('{"field2": roto}\n', 1, id="broken object"),
        pytest.param('12.3 {"field2":21}\n', 1, id="text before the object"),
        pytest.param('{""field2"":21}\n', 1, id="doubled quotes"),
        pytest.param('{"field2":21},\n', 1, id="comma after the object"),
        pytest.param('{"field2":21}\n{"field2":22} x\n', 2, id="text after an object"),
    ],
)
def test_lines_file_that_is_not_valid_json_raises_with_the_line_number(
    tmp_path: Path, text: str, line_number: int
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(text)

    with pytest.raises(JsonFileFormatError) as error_info:
        read(make_reader(path))

    assert error_info.value.line_number == line_number


def test_json_list_that_is_not_valid_json_raises_with_the_line_number(
    tmp_path: Path,
) -> None:
    path = tmp_path / "prueba.json"
    path.write_text('[\n{"field2":21},\n{"field2":22},\n]\n')

    with pytest.raises(JsonFileFormatError) as error_info:
        read(make_reader(path))

    assert error_info.value.line_number == 3


def test_json_list_with_an_item_that_is_not_an_object_raises(tmp_path: Path) -> None:
    path = tmp_path / "prueba.json"
    path.write_text('[{"field2":21}, 5]')

    with pytest.raises(JsonFileFormatError, match="item 2"):
        read(make_reader(path))


def test_load_json_objects_returns_the_objects_of_a_list(tmp_path: Path) -> None:
    path = tmp_path / "prueba.json"
    path.write_text('[{"field2":21},\n{"field2":22}]')

    assert load_json_objects(path) == [{"field2": 21}, {"field2": 22}]


def test_json_object_to_data_dictionaries_gives_one_dictionary_per_key_without_dtype() -> (
    None
):
    dictionaries = json_object_to_data_dictionaries({"field2": 21, "field5": 3.9})

    assert dictionaries == [
        {"key": "field2", "value": 21},
        {"key": "field5", "value": 3.9},
    ]


def test_get_data_returns_the_dictionaries_that_validate_python_instantiates(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')

    dictionaries = asyncio.run(make_reader(path)._get_data())

    assert dictionaries == [{"key": "field2", "value": 21}]


def test_a_text_value_is_data_string(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":"calor"}\n')

    (item,) = read(make_reader(path))

    assert isinstance(item, DataString)


@pytest.mark.parametrize("value_text", ["true", "null", "[1]", "NaN", "Infinity"])
def test_a_value_that_is_not_valid_data_becomes_a_data_error_with_its_key(
    tmp_path: Path, value_text: str
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":' + value_text + ',"field3":5}\n')

    error_item, valid_item = read(make_reader(path))

    assert isinstance(error_item, DataError)
    assert error_item.key == "field2"
    assert isinstance(valid_item, DataInteger)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read(make_reader(tmp_path / "no-existe.txt"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            LINE,
            {
                "field1": 1798101720,
                "field2": 21,
                "field3": 1013,
                "field4": 50,
                "field5": 3.9,
            },
            id="clean",
        ),
        pytest.param(
            " " + '{"field2":21}' + "\r\n", {"field2": 21}, id="spaces around"
        ),
        pytest.param("12.3 " + '{"field2":21}', None, id="text before"),
        pytest.param('"{""field2"":21}"', None, id="csv quotes"),
        pytest.param("T=21,P=1013", None, id="old format"),
        pytest.param("[1, 2]", None, id="not an object"),
    ],
)
def test_parse_json_object(text: str, expected: dict[str, object] | None) -> None:
    assert parse_json_object(text) == expected


def test_unknown_config_field_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        JsonFileReaderConfig(file_path=tmp_path, fichero="x")  # type: ignore[call-arg]


def test_json_list_with_one_object_per_line(tmp_path: Path) -> None:
    path = tmp_path / "prueba.json"
    path.write_text(f"[\n{LINE},\n{LINE.replace('"field2":21', '"field2":22')}\n]\n")
    reader = make_reader(path)

    assert read(reader)[1].value == 21
    assert read(reader)[1].value == 22
    assert read(reader) == []


def test_objects_are_read_whatever_the_lines_they_are_in(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21} {"field2":22}\n{\n  "field2": 23\n}\n')
    reader = make_reader(path)

    assert values(read(reader)) == [("field2", 21)]
    assert values(read(reader)) == [("field2", 22)]
    assert values(read(reader)) == [("field2", 23)]
    assert read(reader) == []


def test_error_inside_an_object_spread_over_lines_tells_its_line(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n{\n  "field2": roto\n}\n')

    with pytest.raises(JsonFileFormatError) as error_info:
        read(make_reader(path))

    assert error_info.value.line_number == 3


def test_object_followed_by_a_list_raises_because_it_is_not_an_object(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n[1, 2]\n')

    with pytest.raises(JsonFileFormatError, match="item 2"):
        read(make_reader(path))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param('{"a":1}{"b":2}', '{"a":1},{"b":2}', id="together"),
        pytest.param('{"a":1}\n{"b":2}\n', '{"a":1},\n{"b":2}\n', id="lines"),
        pytest.param('{"a":{"b":1}}', '{"a":{"b":1}}', id="nested object is one"),
        pytest.param("", "", id="empty"),
        pytest.param('{"a":1} x', '{"a":1}, x', id="text after is kept"),
    ],
)
def test_insert_commas_between_objects(text: str, expected: str) -> None:
    assert insert_commas_between_objects(text) == expected
