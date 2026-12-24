import asyncio
import sys
from pathlib import Path
from typing import Any, BinaryIO, Literal

from pydantic import Field

from microbit_projects_tools.readers.abcs import (
    DataReaderAbstractConfig,
    DataReaderBase,
    build_data_dictionary,
)

CAN_LOCK_FILES = sys.platform != "win32"
"""Whether the platform has fcntl to lock the file; Windows does not."""

if sys.platform != "win32":
    import fcntl


class TextFileReaderConfig(DataReaderAbstractConfig):
    """
    Configuration class for the TextFileReader.
    """

    reader_type: Literal["text_file"] = "text_file"
    file_path: Path = Field(
        ...,
        description="Path to the text file to read data from.",
    )


class TextFileReader(DataReaderBase):
    """
    Data reader class for reading data from a text file.

    Each call consumes the first line of the file: the line is returned and removed
    from the file, so the file works as a queue.
    """

    def __init__(
        self,
        config: TextFileReaderConfig,
    ):
        """
        Initializes the TextFileReader with the given configuration.

        Args:
            config: The configuration for the TextFileReader.
        """
        super().__init__(config)
        self.config: TextFileReaderConfig = config

    async def _get_data(
        self,
    ) -> list[dict[str, Any]]:
        """
        Reads the first line of the text file and removes it from the file.

        Returns:
            The dictionary of the first line, without its line ending.

        Raises:
            FileNotFoundError: If the file does not exist.
            EOFError: If the file is empty.
        """
        first_line = await asyncio.to_thread(self._pop_first_line)
        return [build_data_dictionary(self.config, first_line)]

    def _pop_first_line(self) -> str:
        """
        Removes the first line from the file in place and returns it.

        The file is rewritten through the same file descriptor, so it keeps its inode
        and permissions. An exclusive advisory lock is held while doing so; it only
        protects against writers that also take the lock (fcntl.flock). On Windows,
        which has no fcntl, the file is rewritten without a lock.
        """
        with self.config.file_path.open("r+b") as file:
            if CAN_LOCK_FILES:
                fcntl.flock(file, fcntl.LOCK_EX)
            try:
                first_line = self._take_first_line_out_of_open_file(file)
            finally:
                if CAN_LOCK_FILES:
                    fcntl.flock(file, fcntl.LOCK_UN)

        return first_line.removesuffix(b"\r").decode("utf-8")

    def _take_first_line_out_of_open_file(self, file: BinaryIO) -> bytes:
        """
        Cuts the first line out of the open file, rewriting the rest in place.

        Args:
            file: The file, open for reading and writing in binary mode.

        Returns:
            The first line, without its line ending.

        Raises:
            EOFError: If the file is empty.
        """
        content = file.read()
        is_file_empty = not content
        if is_file_empty:
            raise EOFError(f"{self.config.file_path} is empty")

        first_line, _, rest = content.partition(b"\n")
        file.seek(0)
        file.write(rest)
        file.truncate()
        file.flush()
        return first_line
