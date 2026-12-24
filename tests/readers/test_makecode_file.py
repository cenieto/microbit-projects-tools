import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInteger,
)
from microbit_projects_tools.readers.makecode_file import (
    MakeCodeFileReader,
    MakeCodeFileReaderConfig,
    extract_object,
    json_object_to_data,
    to_number,
)

LINE = '{"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}'


def make_reader(path: Path) -> MakeCodeFileReader:
    return MakeCodeFileReader(MakeCodeFileReaderConfig(file_path=path))


def read(reader: MakeCodeFileReader) -> list[Data]:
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


def test_follows_a_growing_file(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    reader = make_reader(path)
    read(reader)

    assert read(reader) == []
    with path.open("a") as file:
        file.write('{"field2":22}\n')

    assert values(read(reader)) == [("field2", 22)]


def test_file_that_got_shorter_is_read_again(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n{"field2":22}\n')
    reader = make_reader(path)
    read(reader)
    read(reader)

    path.write_text('{"field2":5}\n')

    assert values(read(reader)) == [("field2", 5)]


def test_lines_without_object_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('\nhola\n{"field2": roto}\n{"field2":21}\n')

    assert values(read(make_reader(path))) == [("field2", 21)]


def test_crlf_and_last_line_without_newline(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b'{"field2":21}\r\n{"field2":22}')
    reader = make_reader(path)

    assert values(read(reader)) == [("field2", 21)]
    assert values(read(reader)) == [("field2", 22)]
    assert read(reader) == []


def test_unfinished_last_line_is_read_when_complete(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":2')
    reader = make_reader(path)

    assert read(reader) == []
    with path.open("a") as file:
        file.write("1}\n")

    assert values(read(reader)) == [("field2", 21)]


def test_value_that_is_not_a_number_gives_data_error(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":"calor","field3":"1013.5","field4":true}\n')

    temperature, pressure, humidity = read(make_reader(path))

    assert isinstance(temperature, DataError)
    assert temperature.key == "field2"
    assert isinstance(pressure, DataFloat)
    assert pressure.value == 1013.5
    assert isinstance(humidity, DataError)


def test_number_written_as_text_follows_the_same_rule_as_a_number() -> None:
    data = json_object_to_data({"field2": "21", "field3": "3.9"})

    assert [type(item) for item in data] == [DataInteger, DataFloat]


@pytest.mark.parametrize("value", [True, "calor", None, [1], float("inf")])
def test_to_number_refuses_what_is_not_a_finite_number(value: object) -> None:
    with pytest.raises(ValueError, match="not a number"):
        to_number(value)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read(make_reader(tmp_path / "no-existe.txt"))


@pytest.mark.parametrize(
    ("line", "expected"),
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
        pytest.param("12.3 " + '{"field2":21}', {"field2": 21}, id="text before"),
        pytest.param('"{""field2"":21}"', {"field2": 21}, id="csv quotes"),
        pytest.param("\ufeff" + '{"field2":21}', {"field2": 21}, id="bom"),
        pytest.param("T=21,P=1013", None, id="old format"),
        pytest.param("[1, 2]", None, id="not an object"),
        pytest.param("}{", None, id="braces reversed"),
    ],
)
def test_extract_object(line: str, expected: dict[str, object] | None) -> None:
    assert extract_object(line) == expected


def test_unknown_config_field_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        MakeCodeFileReaderConfig(file_path=tmp_path, fichero="x")  # type: ignore[call-arg]


def test_json_list_with_one_object_per_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "prueba.json"
    path.write_text(f"[\n{LINE},\n{LINE.replace('"field2":21', '"field2":22')}\n]\n")
    reader = make_reader(path)

    assert read(reader)[1].value == 21
    assert read(reader)[1].value == 22
    assert read(reader) == []
    assert caplog.records == []
