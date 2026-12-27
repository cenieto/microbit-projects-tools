import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from microbit_projects_tools.line_errors import UnfinishedLastLineError
from microbit_projects_tools.line_parsers.single_value import SingleValueLineParser
from microbit_projects_tools.models.data import DataInfo
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.abcs import (
    FinishedFileReaderBase,
)


@pytest.fixture
def make_reader(tmp_path: Path) -> Callable[[str], FinishedFileReaderBase]:
    """Gives a function that builds the reader of a file with the given text."""

    def make_reader_of_text(file_text: str) -> FinishedFileReaderBase:
        path = tmp_path / "datos.txt"
        path.write_text(file_text)
        return FinishedFileReaderBase(
            LineFileReaderConfig(file_path=path),
            line_parser=SingleValueLineParser(DataInfo(key="note")),
        )

    return make_reader_of_text


def test_get_returns_an_empty_list_when_the_file_has_ended(
    make_reader: Callable[[str], FinishedFileReaderBase],
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader("sol\nnubes\n")

    assert [read_values(reader) for _ in range(3)] == [["sol"], ["nubes"], []]


def test_get_refuses_a_last_line_without_line_ending(
    make_reader: Callable[[str], FinishedFileReaderBase],
) -> None:
    with pytest.raises(UnfinishedLastLineError):
        asyncio.run(make_reader("sol\nnubes").get())
