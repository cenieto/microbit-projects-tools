"""
Generic reader of lines: it puts together a line chunker, which takes the lines out of
the source, and a line parser, which understands each line.

The readers of files, in line_file_readers/, are a combination of both. SerialPortReader,
in serial_port.py, has the same two pieces, but it does not return every line. What
changes from one source to another goes in its chunker (line_chunkers/) and what changes
from one format to another in its parser (line_parsers/).
"""

import asyncio
from collections import deque
from dataclasses import dataclass
from typing import cast

from microbit_projects_tools.line_chunkers.abcs import LineChunkerBase
from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.readers.abcs import (
    ReaderAbstract,
    ReaderAbstractConfig,
)


@dataclass(frozen=True)
class ParsedLine:
    """
    A line of the source, already parsed.
    """

    line_number: int
    """The number of the line, starting at 1; empty lines count too."""
    data: list[Data]
    """One Data per value of the line; a DataError for each value that is not valid."""


class LineReaderBase(ReaderAbstract):
    """
    Reader that returns the data of one line per call to get().

    Empty lines are skipped. get() returns an empty list when the chunker has no lines:
    whether that is the end or only a pause depends on the chunker.
    """

    def __init__(
        self,
        config: ReaderAbstractConfig,
        line_chunker: LineChunkerBase,
        line_parser: LineParserBase,
    ) -> None:
        """
        Initializes the reader; nothing is read until the first get().

        Args:
            config: The configuration of the reader.
            line_chunker: Takes the lines out of the source.
            line_parser: Turns each line into Data.
        """
        super().__init__(config)
        self._line_chunker = line_chunker
        self._line_parser = line_parser
        self._pending_lines: deque[str] = deque()
        self._line_number = 0

    def close(self) -> None:
        """
        Releases the source.
        """
        self._line_chunker.close()

    async def get(self) -> list[Data]:
        """
        Reads and parses the next line.

        Returns:
            The Data of the line; an empty list if there are no lines.

        Raises:
            LineFormatError: If the line is wrong; it has the number of the line.
        """
        parsed_line = await asyncio.to_thread(self._parse_next_line)
        has_no_line = parsed_line is None
        if has_no_line:
            return []
        return cast(ParsedLine, parsed_line).data

    def _parse_next_line(self) -> ParsedLine | None:
        """
        Parses the next line that is not empty.

        Returns:
            The line, or None if the chunker has no more lines.

        Raises:
            LineFormatError: If the line is wrong; it has the number of the line.
        """
        while self._has_pending_lines_after_loading():
            line_text = self._pending_lines.popleft()
            self._line_number += 1
            has_text = bool(line_text.strip())
            if has_text:
                return self._parse_line_with_its_number(line_text)
        return None

    def _has_pending_lines_after_loading(self) -> bool:
        """
        Tells whether there are lines to parse, asking the chunker for more if needed.

        Raises:
            LineFormatError: If the chunker finds a wrong line; it has its number.
        """
        needs_more_lines = not self._pending_lines
        if needs_more_lines:
            try:
                self._pending_lines.extend(self._line_chunker.get_lines())
            except LineFormatError as error:
                error.line_number = self._line_number + 1
                raise
        return bool(self._pending_lines)

    def _parse_line_with_its_number(self, line_text: str) -> ParsedLine:
        """
        Parses a line, adding its number to the error if it is wrong.
        """
        try:
            data = self._line_parser.parse_line(line_text)
        except LineFormatError as error:
            error.line_number = self._line_number
            raise
        return ParsedLine(self._line_number, data)
