import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import Data, DataError, DataFloat
from microbit_projects_tools.readers.makecode_file import (
    MakeCodeFileReader,
    MakeCodeFileReaderConfig,
    MakeCodeMeasurement,
    extract_object,
)

LINE = '{"field2":21,"field3":1013,"field4":50,"field5":3.9}'


def make_reader(path: Path, **config: object) -> MakeCodeFileReader:
    return MakeCodeFileReader(
        MakeCodeFileReaderConfig.model_validate({"file_path": path, **config})
    )


def read(reader: MakeCodeFileReader) -> list[Data]:
    return asyncio.run(reader.get())


def values(data: list[Data]) -> list[tuple[str, object, str | None]]:
    return [(item.key, item.value, item.unit) for item in data]


def test_returns_one_data_float_per_measurement(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(LINE + "\n")

    data = read(make_reader(path))

    assert all(isinstance(item, DataFloat) for item in data)
    assert values(data) == [
        ("temperature", 21.0, "C"),
        ("pressure", 1013.0, "hPa"),
        ("humidity_relative", 50.0, "%"),
        ("battery", 3.9, "V"),
    ]


def test_returns_one_line_per_call_without_changing_the_file(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    content = '{"field2":21}\n{"field2":22}\n'
    path.write_text(content)
    reader = make_reader(path)

    assert values(read(reader)) == [("temperature", 21.0, "C")]
    assert values(read(reader)) == [("temperature", 22.0, "C")]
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

    assert values(read(reader)) == [("temperature", 22.0, "C")]


def test_file_that_got_shorter_is_read_again(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n{"field2":22}\n')
    reader = make_reader(path)
    read(reader)
    read(reader)

    path.write_text('{"field2":5}\n')

    assert values(read(reader)) == [("temperature", 5.0, "C")]


def test_lines_without_object_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('\nhola\n{"field2": roto}\n{"field2":21}\n')

    assert values(read(make_reader(path))) == [("temperature", 21.0, "C")]


def test_crlf_and_last_line_without_newline(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b'{"field2":21}\r\n{"field2":22}')
    reader = make_reader(path)

    assert values(read(reader)) == [("temperature", 21.0, "C")]
    assert values(read(reader)) == [("temperature", 22.0, "C")]
    assert read(reader) == []


def test_unfinished_last_line_is_read_when_complete(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":2')
    reader = make_reader(path)

    assert read(reader) == []
    with path.open("a") as file:
        file.write("1}\n")

    assert values(read(reader)) == [("temperature", 21.0, "C")]


def test_value_that_is_not_a_number_gives_data_error(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":"calor","field3":"1013.5","field4":true}\n')

    temperature, pressure, humidity = read(make_reader(path))

    assert isinstance(temperature, DataError)
    assert temperature.key == "temperature"
    assert isinstance(pressure, DataFloat)
    assert pressure.value == 1013.5
    assert isinstance(humidity, DataError)


def test_unknown_names_are_ignored_and_missing_ones_left_out(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"viento":3,"field4":40}\n')

    assert values(read(make_reader(path))) == [("humidity_relative", 40.0, "%")]


def test_custom_measurements(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"T":21,"P":1013}\n')
    reader = make_reader(
        path, measurements={"T": MakeCodeMeasurement(key="temperature")}
    )

    assert values(read(reader)) == [("temperature", 21.0, None)]


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read(make_reader(tmp_path / "no-existe.txt"))


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            LINE,
            {"field2": 21, "field3": 1013, "field4": 50, "field5": 3.9},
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
    path.write_text(f"[\n{LINE},\n{LINE.replace('21', '22')}\n]\n")
    reader = make_reader(path)

    assert read(reader)[0].value == 21.0
    assert read(reader)[0].value == 22.0
    assert read(reader) == []
    assert caplog.records == []


def test_measurement_marked_as_text_gives_data_string(tmp_path: Path) -> None:
    path = tmp_path / "datos.json"
    path.write_text('{"field1":"2026-12-24T09:42:00","field2":21}\n')
    reader = make_reader(
        path,
        measurements={
            "field1": {"key": "field1", "is_text": True},
            "field2": {"key": "field2"},
        },
    )

    data = read(reader)

    assert [(item.dtype, item.key, item.value) for item in data] == [
        ("string", "field1", "2026-12-24T09:42:00"),
        ("float", "field2", 21.0),
    ]
