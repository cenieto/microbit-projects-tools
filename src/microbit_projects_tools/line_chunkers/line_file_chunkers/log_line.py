"""
Line chunker of a log: a file that other programs may still be writing.
"""

from pathlib import Path
from typing import BinaryIO

from microbit_projects_tools.line_chunkers.abcs import (
    LINE_ENDING,
    decode_complete_lines,
)
from microbit_projects_tools.line_chunkers.line_file_chunkers.abcs import (
    DEFAULT_CHUNK_SIZE_IN_BYTES,
    PositionedLineChunkerBase,
)
from microbit_projects_tools.line_errors import LogModifiedError


class LogLineChunker(PositionedLineChunkerBase):
    """
    Gives the lines of a file to which other programs may add lines at the end.

    The file is opened, read from the last position and closed on every get_lines(), so
    it is never held. An empty list means that there is nothing new for now. A last
    line without a line ending is still being written: it is left for a later call.

    Only adding at the end is safe. Before each chunk, the last line that was given
    must still be where it was; if not, something before it was inserted, removed or
    cut, and the position is no longer valid. A change of an older line that keeps its
    length is not noticed, and neither is a line inserted among identical ones.
    """

    def __init__(
        self, file_path: Path, chunk_size_in_bytes: int = DEFAULT_CHUNK_SIZE_IN_BYTES
    ) -> None:
        """
        Initializes the chunker.

        Args:
            file_path: The file to read.
            chunk_size_in_bytes: How much is read at once.
        """
        super().__init__(file_path, chunk_size_in_bytes)
        self._last_line_given = b""

    def get_lines(self) -> list[str]:
        """
        Reads what follows the last line that was given.

        Returns:
            The complete lines of the chunk; an empty list if there are no new ones.

        Raises:
            OSError: If the file cannot be read.
            LogModifiedError: If the part already read has changed.
        """
        with self._file_path.open("rb") as log_file:
            self._raise_if_the_part_already_read_changed(log_file)
            complete_lines, _ = self._read_chunk_from_position(log_file)
        has_new_lines = bool(complete_lines)
        if has_new_lines:
            self._last_line_given = find_last_line(complete_lines)
        return decode_complete_lines(complete_lines)

    def rewind(self) -> None:
        """
        Goes back to the beginning of the file and forgets the last line.
        """
        super().rewind()
        self._last_line_given = b""

    def close(self) -> None:
        """
        Does nothing: the file is not held between two calls.
        """

    def _raise_if_the_part_already_read_changed(self, log_file: BinaryIO) -> None:
        """
        Checks that the last line that was given is still in its place.

        Args:
            log_file: The log, open for reading in binary mode.

        Raises:
            LogModifiedError: If it is not.
        """
        length_of_last_line = len(self._last_line_given)
        log_file.seek(self._position_in_bytes - length_of_last_line)
        text_in_its_place = log_file.read(length_of_last_line)
        is_last_line_in_its_place = text_in_its_place == self._last_line_given
        if not is_last_line_in_its_place:
            raise LogModifiedError(
                f"{self._file_path}: the part already read was modified"
            )


def find_last_line(complete_lines: bytes) -> bytes:
    """
    Returns the last of some complete lines, with its line ending.

    Args:
        complete_lines: One or more lines; each one ends with a line ending.
    """
    end_of_previous_line = complete_lines.rfind(LINE_ENDING, 0, -1)
    return complete_lines[end_of_previous_line + 1 :]
