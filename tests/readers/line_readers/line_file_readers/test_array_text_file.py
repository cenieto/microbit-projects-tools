import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.models.data import DataFloat, DataInteger
from microbit_projects_tools.readers.line_readers.line_file_readers.array_text_file import (
    ArrayTextFileDataInfo,
    ArrayTextFileReader,
    ArrayTextFileReaderConfig,
)


@pytest.fixture
def array_file_path(tmp_path: Path) -> Path:
    """A file whose lines are a temperature, a pressure and another temperature."""
    path = tmp_path / "data.txt"
    path.write_text("21.5,1013,20.1\n22.0,1012,20.4\n")
    return path


@pytest.fixture
def array_reader(array_file_path: Path) -> ArrayTextFileReader:
    """Reader of array_file_path, with the key and dtype of each value."""
    config = ArrayTextFileReaderConfig(
        file_path=array_file_path,
        data_configs=[
            ArrayTextFileDataInfo(key="temperature", dtype="float", units="C"),
            ArrayTextFileDataInfo(key="pressure", dtype="integer", units="hPa"),
            ArrayTextFileDataInfo(key="inside_temperature", dtype="float", units="C"),
        ],
    )
    return ArrayTextFileReader(config)


def test_get_returns_the_data_of_the_first_line(
    array_reader: ArrayTextFileReader,
) -> None:
    data_list = asyncio.run(array_reader.get())

    assert [data.value for data in data_list] == [21.5, 1013, 20.1]


def test_get_returns_the_data_of_the_next_line_on_the_second_call(
    array_reader: ArrayTextFileReader,
) -> None:
    asyncio.run(array_reader.get())

    data_list = asyncio.run(array_reader.get())

    assert [data.value for data in data_list] == [22.0, 1012, 20.4]


def test_get_returns_an_integer_for_an_integer_value(
    array_reader: ArrayTextFileReader,
) -> None:
    (_, pressure_data, _) = asyncio.run(array_reader.get())

    assert isinstance(pressure_data, DataInteger)


def test_get_returns_a_float_for_a_float_value(
    array_reader: ArrayTextFileReader,
) -> None:
    (temperature_data, _, _) = asyncio.run(array_reader.get())

    assert isinstance(temperature_data, DataFloat)


def test_get_returns_an_empty_list_when_the_file_has_ended(
    array_reader: ArrayTextFileReader,
) -> None:
    asyncio.run(array_reader.get())
    asyncio.run(array_reader.get())

    assert asyncio.run(array_reader.get()) == []


def test_get_raises_when_a_line_has_a_wrong_number_of_values(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5,1013\n")
    config = ArrayTextFileReaderConfig(
        file_path=path,
        data_configs=[
            ArrayTextFileDataInfo(key="temperature", dtype="float"),
            ArrayTextFileDataInfo(key="pressure", dtype="integer"),
            ArrayTextFileDataInfo(key="inside_temperature", dtype="float"),
        ],
    )

    with pytest.raises(LineFormatError, match="expected 3 values"):
        asyncio.run(ArrayTextFileReader(config).get())


def test_array_text_file_data_info_refuses_a_missing_dtype() -> None:
    with pytest.raises(ValidationError):
        ArrayTextFileDataInfo(key="temperature")  # type: ignore[call-arg]


def test_array_text_file_reader_config_refuses_repeated_keys(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="same key"):
        ArrayTextFileReaderConfig(
            file_path=tmp_path / "data.txt",
            data_configs=[
                ArrayTextFileDataInfo(key="temperature", dtype="float"),
                ArrayTextFileDataInfo(key="temperature", dtype="float"),
            ],
        )


def test_get_does_not_change_the_file(
    array_reader: ArrayTextFileReader, array_file_path: Path
) -> None:
    asyncio.run(array_reader.get())

    assert array_file_path.read_text() == "21.5,1013,20.1\n22.0,1012,20.4\n"
