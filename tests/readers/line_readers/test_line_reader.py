import asyncio
from collections.abc import Callable

import pytest

from microbit_projects_tools.line_chunkers.abcs import LineChunkerBase
from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.json_line import JsonLineParser
from microbit_projects_tools.models.data import DataError
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase


class FakeLineChunker(LineChunkerBase):
    """Gives the chunks of lines it was made with, and then nothing."""

    def __init__(self, chunks: list[list[str]]) -> None:
        self.chunks = chunks
        self.is_closed = False

    def get_lines(self) -> list[str]:
        return self.chunks.pop(0) if self.chunks else []

    def close(self) -> None:
        self.is_closed = True


def make_reader(chunks: list[list[str]]) -> LineReaderBase:
    return LineReaderBase(
        ReaderAbstractConfig(), FakeLineChunker(chunks), JsonLineParser()
    )


def test_get_returns_one_line_per_call_of_the_same_chunk(
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader([['{"field2":21}', '{"field2":22}']])

    assert [read_values(reader), read_values(reader)] == [[21], [22]]


def test_get_asks_for_another_chunk_when_the_lines_are_used_up(
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader([['{"field2":21}'], ['{"field2":22}']])

    assert [read_values(reader), read_values(reader)] == [[21], [22]]


def test_get_returns_an_empty_list_when_the_chunker_has_no_lines(
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    assert read_values(make_reader([])) == []


def test_get_goes_on_when_the_chunker_has_lines_again(
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader([[], ['{"field2":21}']])
    read_values(reader)

    assert read_values(reader) == [21]


def test_get_skips_the_empty_lines_even_if_they_fill_a_chunk(
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader([["", "  "], ["", '{"field2":21}']])

    assert read_values(reader) == [21]


def test_get_raises_with_the_number_of_the_line_counting_the_empty_ones(
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_reader([['{"field2":21}', ""], ["roto"]])
    read_values(reader)

    with pytest.raises(LineFormatError) as error_info:
        read_values(reader)

    assert error_info.value.line_number == 3


def test_get_gives_a_data_error_for_a_value_that_is_not_valid_data() -> None:
    reader = make_reader([['{"field2":true}']])

    (item,) = asyncio.run(reader.get())

    assert isinstance(item, DataError)


def test_close_closes_the_chunker() -> None:
    chunker = FakeLineChunker([])

    LineReaderBase(ReaderAbstractConfig(), chunker, JsonLineParser()).close()

    assert chunker.is_closed
