import asyncio
from pathlib import Path

import pytest

from microbit_projects_tools.line_chunkers.abcs import LineChunkerBase
from microbit_projects_tools.line_chunkers.file_line import FileLineChunker
from microbit_projects_tools.line_errors import (
    LineFormatError,
    UnfinishedLastLineError,
)
from microbit_projects_tools.line_parsers.json_line import JsonLineParser
from microbit_projects_tools.models.data import DataError
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.line_reader import (
    LineFileReaderBase,
    LineFileReaderConfig,
    LineReaderBase,
)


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


def read_values(reader: LineReaderBase) -> list[object]:
    return [item.value for item in asyncio.run(reader.get())]


def make_file_reader(path: Path, verify_format: bool = True) -> LineFileReaderBase:
    config = LineFileReaderConfig(
        file_path=path, verify_format_before_sending=verify_format
    )
    return LineFileReaderBase(config, FileLineChunker(path), JsonLineParser())


@pytest.fixture
def path_of_file_with_the_second_line_wrong(tmp_path: Path) -> Path:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\nroto\n')
    return path


def test_get_returns_one_line_per_call_of_the_same_chunk() -> None:
    reader = make_reader([['{"field2":21}', '{"field2":22}']])

    assert [read_values(reader), read_values(reader)] == [[21], [22]]


def test_get_asks_for_another_chunk_when_the_lines_are_used_up() -> None:
    reader = make_reader([['{"field2":21}'], ['{"field2":22}']])

    assert [read_values(reader), read_values(reader)] == [[21], [22]]


def test_get_returns_an_empty_list_when_the_chunker_has_no_lines() -> None:
    assert read_values(make_reader([])) == []


def test_get_goes_on_when_the_chunker_has_lines_again() -> None:
    reader = make_reader([[], ['{"field2":21}']])
    read_values(reader)

    assert read_values(reader) == [21]


def test_get_skips_the_empty_lines_even_if_they_fill_a_chunk() -> None:
    reader = make_reader([["", "  "], ["", '{"field2":21}']])

    assert read_values(reader) == [21]


def test_get_raises_with_the_number_of_the_line_counting_the_empty_ones() -> None:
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


def test_verify_format_before_sending_is_true_by_default(tmp_path: Path) -> None:
    config = LineFileReaderConfig(file_path=tmp_path)

    assert config.verify_format_before_sending


def test_get_returns_nothing_of_a_wrong_file_when_the_format_is_verified(
    path_of_file_with_the_second_line_wrong: Path,
) -> None:
    reader = make_file_reader(path_of_file_with_the_second_line_wrong)

    with pytest.raises(LineFormatError) as error_info:
        read_values(reader)

    assert error_info.value.line_number == 2


def test_get_returns_the_lines_before_the_wrong_one_when_it_is_not_verified(
    path_of_file_with_the_second_line_wrong: Path,
) -> None:
    reader = make_file_reader(
        path_of_file_with_the_second_line_wrong, verify_format=False
    )

    assert read_values(reader) == [21]


def test_get_starts_with_the_first_line_after_the_verification(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n{"field2":22}\n')
    reader = make_file_reader(path)

    assert [read_values(reader) for _ in range(3)] == [[21], [22], []]


def test_verify_format_refuses_a_value_that_is_not_valid_data(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n{"field2":null}\n')

    with pytest.raises(LineFormatError) as error_info:
        make_file_reader(path).verify_format()

    assert error_info.value.line_number == 2


def test_verify_format_tells_the_number_of_a_last_line_without_line_ending(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n{"field2":22}')

    with pytest.raises(UnfinishedLastLineError) as error_info:
        make_file_reader(path).verify_format()

    assert error_info.value.line_number == 2


def test_parse_every_line_gives_the_number_of_each_line(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('\n{"field2":21}\n\n{"field2":22}\n')

    parsed_lines = list(make_file_reader(path).parse_every_line())

    assert [parsed_line.line_number for parsed_line in parsed_lines] == [2, 4]
