import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from microbit_projects_tools.line_chunkers.line_file_chunkers.file_line import (
    FileLineChunker,
)
from microbit_projects_tools.line_errors import UnfinishedLastLineError


@pytest.fixture
def file_path(tmp_path: Path) -> Path:
    path = tmp_path / "datos.txt"
    path.write_bytes(b"one\ntwo\nthree\n")
    return path


@pytest.fixture
def chunker(file_path: Path) -> Iterator[FileLineChunker]:
    file_line_chunker = FileLineChunker(file_path)
    yield file_line_chunker
    file_line_chunker.close()


def read_every_chunk(chunker: FileLineChunker) -> list[list[str]]:
    """Returns the lines of every chunk until the end of the file."""
    return list(iter(chunker.get_lines, []))


def test_get_lines_returns_the_complete_lines_of_the_chunk(
    chunker: FileLineChunker,
) -> None:
    assert chunker.get_lines() == ["one", "two", "three"]


def test_get_lines_returns_an_empty_list_at_the_end_of_the_file(
    chunker: FileLineChunker,
) -> None:
    chunker.get_lines()

    assert chunker.get_lines() == []


@pytest.mark.parametrize("chunk_size_in_bytes", [1, 2, 4, 5, 9, 14, 100])
def test_get_lines_gives_every_line_once_whatever_the_size_of_the_chunk(
    file_path: Path, chunk_size_in_bytes: int
) -> None:
    chunker = FileLineChunker(file_path, chunk_size_in_bytes)

    lines = [line for chunk in read_every_chunk(chunker) for line in chunk]
    chunker.close()

    assert lines == ["one", "two", "three"]


def test_get_lines_includes_the_empty_lines(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b"\none\n\n")
    chunker = FileLineChunker(path)

    lines = chunker.get_lines()
    chunker.close()

    assert lines == ["", "one", ""]


def test_get_lines_removes_windows_line_endings_and_the_byte_order_mark(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
    chunker = FileLineChunker(path)

    lines = chunker.get_lines()
    chunker.close()

    assert lines == ["one", "two"]


def test_get_lines_does_not_break_a_character_that_is_cut_between_two_chunks(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text("21°C\n", encoding="utf-8")
    chunker = FileLineChunker(path, chunk_size_in_bytes=3)

    lines = chunker.get_lines()
    chunker.close()

    assert lines == ["21°C"]


def test_get_lines_raises_when_the_last_line_has_no_line_ending(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_bytes(b"one\ntwo")
    chunker = FileLineChunker(path)
    chunker.get_lines()

    with pytest.raises(UnfinishedLastLineError):
        chunker.get_lines()

    chunker.close()


def test_get_lines_raises_when_the_file_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        FileLineChunker(tmp_path / "no-existe.txt").get_lines()


def test_rewind_starts_again_from_the_first_line(chunker: FileLineChunker) -> None:
    chunker.get_lines()

    chunker.rewind()

    assert chunker.get_lines() == ["one", "two", "three"]


def test_close_keeps_the_position(file_path: Path) -> None:
    chunker = FileLineChunker(file_path, chunk_size_in_bytes=4)
    chunker.get_lines()

    chunker.close()

    assert chunker.get_lines() == ["two"]
    chunker.close()


@pytest.mark.skipif(sys.platform == "win32", reason="fcntl does not exist on Windows")
def test_the_file_is_locked_for_the_programs_that_ask_for_the_lock(
    file_path: Path, chunker: FileLineChunker
) -> None:
    chunker.get_lines()

    assert not can_another_program_lock_the_file(file_path)


@pytest.mark.skipif(sys.platform == "win32", reason="fcntl does not exist on Windows")
def test_close_frees_the_file(file_path: Path, chunker: FileLineChunker) -> None:
    chunker.get_lines()

    chunker.close()

    assert can_another_program_lock_the_file(file_path)


def can_another_program_lock_the_file(file_path: Path) -> bool:
    """Tells whether another process gets an exclusive lock on the file."""
    program = (
        "import fcntl, sys\n"
        "fcntl.flock(open(sys.argv[1], 'r+'), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", program, str(file_path)],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows enforces it")
def test_on_windows_another_program_cannot_write_the_file(
    file_path: Path, chunker: FileLineChunker
) -> None:
    chunker.get_lines()

    with pytest.raises(PermissionError):
        file_path.open("a")


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows enforces it")
def test_on_windows_another_program_can_read_the_file(
    file_path: Path, chunker: FileLineChunker
) -> None:
    chunker.get_lines()

    assert file_path.read_bytes() == b"one\ntwo\nthree\n"
