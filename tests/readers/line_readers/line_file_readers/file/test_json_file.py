import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.models.data import DataFloat, DataInteger
from microbit_projects_tools.readers.line_readers.line_file_readers.file.json_file import (
    JsonFileReader,
    JsonFileReaderConfig,
)


@pytest.fixture
def file_path(tmp_path: Path) -> Path:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21,"field5":3.9}\n')
    return path


@pytest.fixture
def reader(file_path: Path) -> JsonFileReader:
    return JsonFileReader(JsonFileReaderConfig(file_path=file_path))


def test_get_returns_the_values_of_the_line_with_their_type(
    reader: JsonFileReader,
) -> None:
    data = asyncio.run(reader.get())

    assert [type(item) for item in data] == [DataInteger, DataFloat]


def test_get_returns_an_empty_list_at_the_end_of_the_file(
    reader: JsonFileReader,
) -> None:
    asyncio.run(reader.get())

    assert asyncio.run(reader.get()) == []


def test_get_does_not_change_the_file(file_path: Path, reader: JsonFileReader) -> None:
    asyncio.run(reader.get())

    assert file_path.read_text() == '{"field2":21,"field5":3.9}\n'


def test_get_raises_when_the_file_does_not_exist(tmp_path: Path) -> None:
    config = JsonFileReaderConfig(file_path=tmp_path / "no-existe.txt")

    with pytest.raises(FileNotFoundError):
        asyncio.run(JsonFileReader(config).get())


def test_config_rejects_an_unknown_field(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        JsonFileReaderConfig(file_path=tmp_path, fichero="x")  # type: ignore[call-arg]


def test_get_refuses_the_file_when_a_line_has_other_keys_than_the_data_configs(
    file_path: Path,
) -> None:
    config = JsonFileReaderConfig.model_validate(
        {"file_path": file_path, "data_configs": [{"key": "field2"}]}
    )

    with pytest.raises(LineFormatError) as error_info:
        asyncio.run(JsonFileReader(config).get())

    assert error_info.value.line_number == 1
