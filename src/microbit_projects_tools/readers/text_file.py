import asyncio
import sys
from pathlib import Path
from typing import Literal

from pydantic import Field

from microbit_projects_tools.readers.abcs import (
    DataReaderAbstractConfig,
    DataReaderBase,
)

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
    ) -> str:
        """
        Reads the first line of the text file and removes it from the file.

        Returns:
            The first line, without its line ending.

        Raises:
            FileNotFoundError: If the file does not exist.
            EOFError: If the file is empty.
        """
        return await asyncio.to_thread(self._pop_first_line)

    def _pop_first_line(self) -> str:
        """
        Removes the first line from the file in place and returns it.

        The file is rewritten through the same file descriptor, so it keeps its inode
        and permissions. An exclusive advisory lock is held while doing so; it only
        protects against writers that also take the lock (fcntl.flock). On Windows,
        which has no fcntl, the file is rewritten without a lock.
        """
        with self.config.file_path.open("r+b") as file:
            if sys.platform != "win32":
                fcntl.flock(file, fcntl.LOCK_EX)
            try:
                content = file.read()
                if not content:
                    raise EOFError(f"{self.config.file_path} is empty")

                first_line, _, rest = content.partition(b"\n")
                file.seek(0)
                file.write(rest)
                file.truncate()
                file.flush()
            finally:
                if sys.platform != "win32":
                    fcntl.flock(file, fcntl.LOCK_UN)

        return first_line.removesuffix(b"\r").decode("utf-8")
