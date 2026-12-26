import asyncio
from pathlib import Path

import pytest

from microbit_projects_tools.line_errors import LineFormatError, LogModifiedError
from microbit_projects_tools.readers.line_readers.line_file_readers.log.json_log import (
    JsonLogReader,
    JsonLogReaderConfig,
)


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    path = tmp_path / "registro.txt"
    path.write_text('{"field2":21}\n')
    return path


@pytest.fixture
def reader_at_the_end(log_path: Path) -> JsonLogReader:
    """A reader that has already returned the only line of the log."""
    reader = JsonLogReader(JsonLogReaderConfig(file_path=log_path))
    asyncio.run(reader.get())
    return reader


def append_to_log(log_path: Path, text: str) -> None:
    with log_path.open("a") as log_file:
        log_file.write(text)


def test_get_returns_an_empty_list_while_there_is_nothing_new(
    reader_at_the_end: JsonLogReader,
) -> None:
    assert asyncio.run(reader_at_the_end.get()) == []


def test_get_returns_a_line_that_another_program_added(
    log_path: Path, reader_at_the_end: JsonLogReader
) -> None:
    append_to_log(log_path, '{"field2":22}\n')

    (item,) = asyncio.run(reader_at_the_end.get())

    assert item.value == 22


def test_get_raises_with_the_number_of_a_wrong_line_that_was_added(
    log_path: Path, reader_at_the_end: JsonLogReader
) -> None:
    append_to_log(log_path, "roto\n")

    with pytest.raises(LineFormatError) as error_info:
        asyncio.run(reader_at_the_end.get())

    assert error_info.value.line_number == 2


def test_get_raises_when_the_part_already_read_was_modified(
    log_path: Path, reader_at_the_end: JsonLogReader
) -> None:
    log_path.write_text('{"field2":10}\n{"field2":21}\n')

    with pytest.raises(LogModifiedError):
        asyncio.run(reader_at_the_end.get())
