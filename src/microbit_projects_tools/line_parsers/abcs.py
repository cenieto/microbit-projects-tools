"""
Base class of the line parsers: the objects that understand the text of one line.

A parser checks that a line has the structure it expects and gives the data it holds.
It does not know where the line comes from.
"""

from abc import ABC, abstractmethod
from typing import Any


class LineParserBase(ABC):
    """
    Turns the text of a line into the dictionaries of its data.
    """

    @abstractmethod
    def parse_line(self, line_text: str) -> list[dict[str, Any]]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            One dictionary per value, with what data_adapter.validate_python needs to
            instantiate it, see DataReaderBase.

        Raises:
            LineFormatError: If the line does not have the expected structure.
        """
