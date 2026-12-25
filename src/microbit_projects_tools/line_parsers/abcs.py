"""
Base class of the line parsers: the objects that understand the text of one line.

A parser checks that a line has the structure it expects and gives the data it holds.
It does not know where the line comes from.
"""

from abc import ABC, abstractmethod

from microbit_projects_tools.models.data import Data


class LineParserBase(ABC):
    """
    Turns the text of a line into its Data.
    """

    @abstractmethod
    def parse_line(self, line_text: str) -> list[Data]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            One Data per value of the line. A value that is not valid gives a DataError
            with its key, so the other values of the line are not lost.

        Raises:
            LineFormatError: If the line does not have the expected structure.
        """
