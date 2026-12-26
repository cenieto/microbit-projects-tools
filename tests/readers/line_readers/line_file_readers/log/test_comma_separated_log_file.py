import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from microbit_projects_tools.line_errors import LineFormatError, LogModifiedError
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.comma_separated_log_file import (
    CommaSeparatedLogFileReader,
    CommaSeparatedLogFileReaderConfig,
)


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    path = tmp_path / "registro.txt"
    path.write_text("21.5,50\n")
    return path


@pytest.fixture
def reader_at_the_end(log_path: Path) -> CommaSeparatedLogFileReader:
    """A reader that has already returned the only line of the log."""
    reader = CommaSeparatedLogFileReader(
        CommaSeparatedLogFileReaderConfig(
            file_path=log_path,
            data_configs=[
                TextFileDataInfo(key="temperature", dtype="float", units="C"),
                TextFileDataInfo(key="humidity", dtype="integer", units="%"),
            ],
        )
    )
    asyncio.run(reader.get())
    return reader


def append_to_log(log_path: Path, text: str) -> None:
    with log_path.open("a") as log_file:
        log_file.write(text)


def test_get_returns_a_line_that_another_program_added(
    log_path: Path,
    reader_at_the_end: CommaSeparatedLogFileReader,
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    append_to_log(log_path, "22.5,519\n")

    assert read_values(reader_at_the_end) == [22.5, 519]


def test_get_leaves_a_line_without_line_ending_for_later(
    log_path: Path, reader_at_the_end: CommaSeparatedLogFileReader
) -> None:
    append_to_log(log_path, "22.5,519")

    assert asyncio.run(reader_at_the_end.get()) == []


def test_get_raises_when_the_part_already_read_was_modified(
    log_path: Path, reader_at_the_end: CommaSeparatedLogFileReader
) -> None:
    log_path.write_text("22.5,519\n21.5,50\n")

    with pytest.raises(LogModifiedError):
        asyncio.run(reader_at_the_end.get())


def test_get_raises_with_the_number_of_an_added_line_with_other_number_of_values(
    log_path: Path, reader_at_the_end: CommaSeparatedLogFileReader
) -> None:
    append_to_log(log_path, "22.5\n")

    with pytest.raises(LineFormatError) as error_info:
        asyncio.run(reader_at_the_end.get())

    assert error_info.value.line_number == 2
