"""
Line chunker of a finished file, which other programs cannot change meanwhile.
"""

from pathlib import Path
from typing import BinaryIO, cast

from microbit_projects_tools.line_chunkers.abcs import decode_complete_lines
from microbit_projects_tools.line_chunkers.line_file_chunkers.abcs import (
    DEFAULT_CHUNK_SIZE_IN_BYTES,
    PositionedLineChunkerBase,
)
from microbit_projects_tools.line_chunkers.line_file_chunkers.locked_file import (
    open_file_that_others_cannot_modify,
)
from microbit_projects_tools.line_errors import UnfinishedLastLineError


class FileLineChunker(PositionedLineChunkerBase):
    """
    Gives the lines of a file that is already complete.

    The file stays open and locked from the first get_lines() to close(), see
    locked_file.py, so what was checked is what is read. An empty list means the end
    of the file. Every line, also the last one, must end with a line ending.
    """

    def __init__(
        self, file_path: Path, chunk_size_in_bytes: int = DEFAULT_CHUNK_SIZE_IN_BYTES
    ) -> None:
        """
        Initializes the chunker; the file is opened by the first get_lines().

        Args:
            file_path: The file to read.
            chunk_size_in_bytes: How much is read at once.
        """
        super().__init__(file_path, chunk_size_in_bytes)
        self._locked_file: BinaryIO | None = None

    def get_lines(self) -> list[str]:
        """
        Reads the next chunk of the file, opening and locking it if needed.

        Returns:
            The complete lines of the chunk; an empty list at the end of the file.

        Raises:
            OSError: If the file cannot be opened, or another program is writing it.
            UnfinishedLastLineError: If the last line has no line ending.
        """
        locked_file = self._open_if_needed()
        complete_lines, unfinished_line = self._read_chunk_from_position(locked_file)
        is_last_line_unfinished = not complete_lines and bool(unfinished_line)
        if is_last_line_unfinished:
            raise UnfinishedLastLineError
        return decode_complete_lines(complete_lines)

    def close(self) -> None:
        """
        Closes the file, if it is open, so other programs can change it again.
        """
        is_file_open = self._locked_file is not None
        if is_file_open:
            cast(BinaryIO, self._locked_file).close()
            self._locked_file = None

    def _open_if_needed(self) -> BinaryIO:
        """
        Returns the open and locked file.
        """
        is_file_closed = self._locked_file is None
        if is_file_closed:
            self._locked_file = open_file_that_others_cannot_modify(self._file_path)
        return cast(BinaryIO, self._locked_file)
