from collections.abc import Callable
from pathlib import Path

import pytest

from microbit_projects_tools.line_chunkers.line_file_chunkers.file_line import (
    FileLineChunker,
)
from microbit_projects_tools.line_errors import (
    LineFormatError,
    UnfinishedLastLineError,
)
from microbit_projects_tools.line_parsers.json_line import JsonLineParser
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)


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


def test_verify_format_before_sending_is_true_by_default(tmp_path: Path) -> None:
    config = LineFileReaderConfig(file_path=tmp_path)

    assert config.verify_format_before_sending


def test_get_returns_nothing_of_a_wrong_file_when_the_format_is_verified(
    path_of_file_with_the_second_line_wrong: Path,
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_file_reader(path_of_file_with_the_second_line_wrong)

    with pytest.raises(LineFormatError) as error_info:
        read_values(reader)

    assert error_info.value.line_number == 2


def test_get_returns_the_lines_before_the_wrong_one_when_it_is_not_verified(
    path_of_file_with_the_second_line_wrong: Path,
    read_values: Callable[[LineReaderBase], list[object]],
) -> None:
    reader = make_file_reader(
        path_of_file_with_the_second_line_wrong, verify_format=False
    )

    assert read_values(reader) == [21]


def test_get_starts_with_the_first_line_after_the_verification(
    tmp_path: Path, read_values: Callable[[LineReaderBase], list[object]]
) -> None:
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
