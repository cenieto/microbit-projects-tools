import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from microbit_projects_tools.line_errors import LineFormatError, UnfinishedLastLineError
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.comma_separated_text_file import (
    CommaSeparatedTextFileReader,
    CommaSeparatedTextFileReaderConfig,
)


@pytest.fixture
def make_reader(tmp_path: Path) -> Callable[[str], CommaSeparatedTextFileReader]:
    """Gives a function that builds the reader of a file with the given text."""

    def make_reader_of_text(file_text: str) -> CommaSeparatedTextFileReader:
        path = tmp_path / "datos.txt"
        path.write_text(file_text)
        return CommaSeparatedTextFileReader(
            CommaSeparatedTextFileReaderConfig(
                file_path=path,
                data_configs=[
                    TextFileDataInfo(key="temperature", dtype="float", units="C"),
                    TextFileDataInfo(key="humidity", dtype="integer", units="%"),
                ],
            )
        )

    return make_reader_of_text


def test_get_returns_the_values_of_one_line_per_call(
    make_reader: Callable[[str], CommaSeparatedTextFileReader],
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader("21.5,50\n22.5,51\n")

    assert [read_values(reader) for _ in range(3)] == [[21.5, 50], [22.5, 51], []]


def test_get_returns_nothing_of_a_file_with_a_line_with_other_number_of_values(
    make_reader: Callable[[str], CommaSeparatedTextFileReader],
) -> None:
    reader = make_reader("21.5,50\n22.5\n")

    with pytest.raises(LineFormatError) as error_info:
        asyncio.run(reader.get())

    assert error_info.value.line_number == 2


def test_get_refuses_a_last_line_without_line_ending(
    make_reader: Callable[[str], CommaSeparatedTextFileReader],
) -> None:
    with pytest.raises(UnfinishedLastLineError):
        asyncio.run(make_reader("21.5,50").get())
