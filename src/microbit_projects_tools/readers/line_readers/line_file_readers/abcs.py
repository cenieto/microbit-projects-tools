"""
Generic reader of files with one piece of data per line: a LineReaderBase that can check
the whole file before the first line is returned.
"""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import cast

from pydantic import Field

from microbit_projects_tools.line_chunkers.line_file_chunkers.abcs import (
    PositionedLineChunkerBase,
)
from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase, ParsedLine


class LineFileReaderConfig(ReaderAbstractConfig):
    """
    Base configuration class of the readers of files with one piece of data per line.
    """

    file_path: Path = Field(..., description="Path to the file to read.")
    verify_format_before_sending: bool = Field(
        True,
        description="Whether the whole file is checked before the first line is "
        "returned, so nothing is sent from a file with an error. If false, an error "
        "is only found when its line is reached.",
    )


class LineFileReaderBase(LineReaderBase):
    """
    Line reader of a file: it can go over the whole file and start again.

    The file is never kept in memory, only the lines of one chunk.
    """

    def __init__(
        self,
        config: LineFileReaderConfig,
        line_chunker: PositionedLineChunkerBase,
        line_parser: LineParserBase,
    ) -> None:
        """
        Initializes the reader; nothing is read until the first get().

        Args:
            config: The configuration of the reader.
            line_chunker: Takes the lines out of the file.
            line_parser: Turns each line into Data.
        """
        super().__init__(config, line_chunker, line_parser)
        self._file_line_chunker = line_chunker
        self._is_verification_pending = config.verify_format_before_sending

    async def get(self) -> list[Data]:
        """
        Reads and parses the next line; the first time, checks the whole file before,
        if the configuration asks for it.

        Raises:
            LineFormatError: If a line is wrong; it has the number of the line.
        """
        if self._is_verification_pending:
            await asyncio.to_thread(self.verify_format)
            self._is_verification_pending = False
        return await super().get()

    def verify_format(self) -> None:
        """
        Checks that every line can be parsed and that its values are valid Data, and
        goes back to the beginning.

        Raises:
            LineFormatError: If a line is wrong; it has the number of the line.
        """
        for parsed_line in self.parse_every_line():
            raise_if_a_value_is_not_valid_data(parsed_line)

    def parse_every_line(self) -> Iterator[ParsedLine]:
        """
        Goes over the file from the beginning, one line at a time, and goes back to the
        beginning when it ends or stops.

        Yields:
            Each line that is not empty.

        Raises:
            LineFormatError: If a line is wrong; it has the number of the line.
        """
        self._rewind()
        try:
            while True:
                parsed_line = self._parse_next_line()
                is_end_of_file = parsed_line is None
                if is_end_of_file:
                    return
                yield cast(ParsedLine, parsed_line)
        finally:
            self._rewind()

    def _rewind(self) -> None:
        """
        Goes back to the first line of the file.
        """
        self._file_line_chunker.rewind()
        self._pending_lines.clear()
        self._line_number = 0


def raise_if_a_value_is_not_valid_data(parsed_line: ParsedLine) -> None:
    """
    Checks that every value of a line is valid.

    Args:
        parsed_line: The line.

    Raises:
        LineFormatError: If a value is not valid Data, e.g. a text for a float, or null.
    """
    for data in parsed_line.data:
        is_value_wrong = isinstance(data, DataError)
        if is_value_wrong:
            raise LineFormatError(
                f"the value of {data.key!r} is not valid: {data.value}",
                parsed_line.line_number,
            )
