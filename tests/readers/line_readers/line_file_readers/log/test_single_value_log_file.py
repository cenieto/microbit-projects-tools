import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from microbit_projects_tools.line_errors import LogModifiedError
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.single_value_log_file import (
    SingleValueLogFileReader,
    SingleValueLogFileReaderConfig,
)


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    path = tmp_path / "registro.txt"
    path.write_text("21.5\n")
    return path


@pytest.fixture
def reader_at_the_end(log_path: Path) -> SingleValueLogFileReader:
    """A reader that has already returned the only line of the log."""
    reader = SingleValueLogFileReader(
        SingleValueLogFileReaderConfig(
            file_path=log_path,
            data_config=TextFileDataInfo(key="temperature", dtype="float"),
        )
    )
    asyncio.run(reader.get())
    return reader


def append_to_log(log_path: Path, text: str) -> None:
    with log_path.open("a") as log_file:
        log_file.write(text)


def test_get_returns_a_line_that_another_program_added(
    log_path: Path,
    reader_at_the_end: SingleValueLogFileReader,
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    append_to_log(log_path, "22.75\n")

    assert read_values(reader_at_the_end) == [22.75]


def test_get_leaves_a_line_without_line_ending_for_later(
    log_path: Path, reader_at_the_end: SingleValueLogFileReader
) -> None:
    append_to_log(log_path, "22.75")

    assert asyncio.run(reader_at_the_end.get()) == []


def test_get_raises_when_the_part_already_read_was_modified(
    log_path: Path, reader_at_the_end: SingleValueLogFileReader
) -> None:
    log_path.write_text("22.75\n21.5\n")

    with pytest.raises(LogModifiedError):
        asyncio.run(reader_at_the_end.get())
