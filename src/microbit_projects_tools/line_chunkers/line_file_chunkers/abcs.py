"""
Base classes of the line chunkers of files: they remember where they are, so each
chunk starts after the last line that was given.
"""

from pathlib import Path
from typing import BinaryIO

from microbit_projects_tools.line_chunkers.abcs import (
    LINE_ENDING,
    LineChunkerBase,
)

DEFAULT_CHUNK_SIZE_IN_BYTES = 4096
"""How much of a file is read at once: some 50 lines of the weather station."""


class PositionedLineChunkerBase(LineChunkerBase):
    """
    Base class of the chunkers of files: remembers the position after the last line
    that was given, and the next chunk starts there.
    """

    def __init__(
        self, file_path: Path, chunk_size_in_bytes: int = DEFAULT_CHUNK_SIZE_IN_BYTES
    ) -> None:
        """
        Initializes the chunker; the file is opened by the first get_lines().

        Args:
            file_path: The file to read.
            chunk_size_in_bytes: How much is read at once. A longer line is read whole.
        """
        self._file_path = file_path
        self._chunk_size_in_bytes = chunk_size_in_bytes
        self._position_in_bytes = 0

    def rewind(self) -> None:
        """
        Goes back to the beginning of the file: the next chunk is the first one.
        """
        self._position_in_bytes = 0

    def _read_chunk_from_position(self, open_file: BinaryIO) -> tuple[bytes, bytes]:
        """
        Reads from the position until there is at least one complete line, and moves
        the position to the end of the last complete line.

        Args:
            open_file: The file, open for reading in binary mode.

        Returns:
            The complete lines with their line endings, and the text after them. If
            there are no complete lines, that text is all that is left in the file.
        """
        open_file.seek(self._position_in_bytes)
        chunk = read_until_a_line_is_complete(open_file, self._chunk_size_in_bytes)
        text_of_complete_lines, line_ending, unfinished_line = chunk.rpartition(
            LINE_ENDING
        )
        complete_lines = text_of_complete_lines + line_ending
        self._position_in_bytes += len(complete_lines)
        return complete_lines, unfinished_line


def read_until_a_line_is_complete(
    open_file: BinaryIO, chunk_size_in_bytes: int
) -> bytes:
    """
    Reads chunks of a file until one has a line ending or the file ends.

    Args:
        open_file: The file, open for reading in binary mode.
        chunk_size_in_bytes: How much to read at once.

    Returns:
        Everything that was read.
    """
    everything_read = b""
    should_read_more = True
    while should_read_more:
        chunk = open_file.read(chunk_size_in_bytes)
        everything_read += chunk
        has_line_ending = LINE_ENDING in chunk
        is_end_of_file = not chunk
        should_read_more = not has_line_ending and not is_end_of_file
    return everything_read
