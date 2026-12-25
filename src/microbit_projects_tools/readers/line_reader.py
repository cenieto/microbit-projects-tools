"""
Generic reader of lines: it puts together a line chunker, which takes the lines out of
the source, and a line parser, which understands each line.

A new reader is a combination of both, e.g. JsonLogReader in json_log.py. What changes
from one source to another goes in its chunker (line_chunkers/) and what changes from
one format to another in its parser (line_parsers/).
"""

import asyncio
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from pydantic import Field

from microbit_projects_tools.line_chunkers.abcs import (
    LineChunkerBase,
    PositionedLineChunkerBase,
)
from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import DataError
from microbit_projects_tools.readers.abcs import (
    DataReaderBase,
    ReaderAbstractConfig,
    validate_data_dictionary_or_report_error,
)


@dataclass(frozen=True)
class ParsedLine:
    """
    A line of the source, already parsed.
    """

    line_number: int
    """The number of the line, starting at 1; empty lines count too."""
    data_dictionaries: list[dict[str, Any]]
    """One dictionary per value of the line, see DataReaderBase."""


class LineReaderBase(DataReaderBase):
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
            line_parser: Turns each line into dictionaries of data.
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

    async def _get_data(self) -> list[dict[str, Any]]:
        """
        Reads and parses the next line.

        Returns:
            The dictionaries of the line; an empty list if there are no lines.

        Raises:
            LineFormatError: If the line is wrong; it has the number of the line.
        """
        parsed_line = await asyncio.to_thread(self._parse_next_line)
        has_no_line = parsed_line is None
        if has_no_line:
            return []
        return cast(ParsedLine, parsed_line).data_dictionaries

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
            data_dictionaries = self._line_parser.parse_line(line_text)
        except LineFormatError as error:
            error.line_number = self._line_number
            raise
        return ParsedLine(self._line_number, data_dictionaries)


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
            line_parser: Turns each line into dictionaries of data.
        """
        super().__init__(config, line_chunker, line_parser)
        self._file_line_chunker = line_chunker
        self._is_verification_pending = config.verify_format_before_sending

    async def _get_data(self) -> list[dict[str, Any]]:
        """
        Reads and parses the next line; the first time, checks the whole file before,
        if the configuration asks for it.

        Raises:
            LineFormatError: If a line is wrong; it has the number of the line.
        """
        if self._is_verification_pending:
            await asyncio.to_thread(self.verify_format)
            self._is_verification_pending = False
        return await super()._get_data()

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
    Checks the values of a line with data_adapter.validate_python.

    Args:
        parsed_line: The line.

    Raises:
        LineFormatError: If a value is not valid Data, e.g. a text for a float, or null.
    """
    for data_dictionary in parsed_line.data_dictionaries:
        data = validate_data_dictionary_or_report_error(data_dictionary)
        is_value_wrong = isinstance(data, DataError)
        if is_value_wrong:
            raise LineFormatError(
                f"the value of {data.key!r} is not valid: {data.value}",
                parsed_line.line_number,
            )
