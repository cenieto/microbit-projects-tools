from pathlib import Path

import pytest

from microbit_projects_tools.line_chunkers.line_file_chunkers.log_line import (
    LogLineChunker,
)
from microbit_projects_tools.line_errors import LogModifiedError


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    path = tmp_path / "registro.txt"
    path.write_bytes(b"line 1\nline 2\n")
    return path


@pytest.fixture
def chunker_that_read_the_log(log_path: Path) -> LogLineChunker:
    """A chunker that has already given the two lines of the log."""
    chunker = LogLineChunker(log_path)
    chunker.get_lines()
    return chunker


def append_to_log(log_path: Path, text: bytes) -> None:
    with log_path.open("ab") as log_file:
        log_file.write(text)


def test_get_lines_returns_the_complete_lines(log_path: Path) -> None:
    assert LogLineChunker(log_path).get_lines() == ["line 1", "line 2"]


def test_get_lines_returns_an_empty_list_when_there_is_nothing_new(
    chunker_that_read_the_log: LogLineChunker,
) -> None:
    assert chunker_that_read_the_log.get_lines() == []


def test_get_lines_returns_only_the_lines_that_were_added(
    log_path: Path, chunker_that_read_the_log: LogLineChunker
) -> None:
    append_to_log(log_path, b"line 3\n")

    assert chunker_that_read_the_log.get_lines() == ["line 3"]


def test_get_lines_leaves_a_line_that_is_still_being_written(
    log_path: Path, chunker_that_read_the_log: LogLineChunker
) -> None:
    append_to_log(log_path, b"lin")

    assert chunker_that_read_the_log.get_lines() == []


def test_get_lines_returns_the_whole_line_once_it_is_finished(
    log_path: Path, chunker_that_read_the_log: LogLineChunker
) -> None:
    append_to_log(log_path, b"lin")
    chunker_that_read_the_log.get_lines()
    append_to_log(log_path, b"e 3\n")

    assert chunker_that_read_the_log.get_lines() == ["line 3"]


def test_get_lines_reads_a_log_that_was_empty_at_first(tmp_path: Path) -> None:
    path = tmp_path / "registro.txt"
    path.write_bytes(b"")
    chunker = LogLineChunker(path)
    chunker.get_lines()
    append_to_log(path, b"line 1\n")

    assert chunker.get_lines() == ["line 1"]


@pytest.mark.parametrize(
    "new_content",
    [
        pytest.param(b"line 0\nline 1\nline 2\n", id="inserted, same length"),
        pytest.param(b"new\nline 1\nline 2\n", id="inserted, other length"),
        pytest.param(b"line 2\n", id="first line removed"),
        pytest.param(b"line 1\n", id="last line removed"),
        pytest.param(b"", id="emptied"),
        pytest.param(b"line 1\nLINE 2\n", id="last line changed"),
    ],
)
def test_get_lines_raises_when_the_part_already_read_was_modified(
    log_path: Path, chunker_that_read_the_log: LogLineChunker, new_content: bytes
) -> None:
    log_path.write_bytes(new_content)

    with pytest.raises(LogModifiedError):
        chunker_that_read_the_log.get_lines()


def test_get_lines_gives_every_line_once_with_small_chunks(log_path: Path) -> None:
    chunker = LogLineChunker(log_path, chunk_size_in_bytes=3)

    chunks = [chunker.get_lines() for _ in range(3)]

    assert chunks == [["line 1"], ["line 2"], []]


def test_rewind_starts_again_from_the_first_line(
    chunker_that_read_the_log: LogLineChunker,
) -> None:
    chunker_that_read_the_log.rewind()

    assert chunker_that_read_the_log.get_lines() == ["line 1", "line 2"]


def test_the_log_is_not_held_between_two_calls(
    log_path: Path, chunker_that_read_the_log: LogLineChunker
) -> None:
    new_path = log_path.with_name("otro.txt")

    log_path.rename(new_path)

    with pytest.raises(FileNotFoundError):
        chunker_that_read_the_log.get_lines()
