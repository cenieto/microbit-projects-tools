"""
Parser of a line with a single value, such as "21.5".
"""

from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import Data, build_data_or_report_error
from microbit_projects_tools.readers.abcs import SingleDataReaderAbstractConfig


class SingleValueLineParser(LineParserBase):
    """
    Parser of lines whose whole text is the value; the configuration says the rest.
    """

    def __init__(self, data_config: SingleDataReaderAbstractConfig) -> None:
        """
        Args:
            data_config: Says the key, the dtype and the units of the values. Without a
                dtype, every value is a text.
        """
        self._data_config = data_config

    def parse_line(self, line_text: str) -> list[Data]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            The Data of the value, or a DataError if the text is not valid for the
            dtype.
        """
        return [build_data_or_report_error(self._data_config, line_text)]
