"""
Parser of a line with a single value, such as "21.5".
"""

from typing import Any

from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.readers.abcs import (
    DataReaderAbstractConfig,
    build_data_dictionary,
)


class SingleValueLineParser(LineParserBase):
    """
    Parser of lines whose whole text is the value; the configuration says the rest.
    """

    def __init__(self, config: DataReaderAbstractConfig) -> None:
        """
        Args:
            config: Says the dtype, the key and the unit of the values.
        """
        self._config = config

    def parse_line(self, line_text: str) -> list[dict[str, Any]]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            The dictionary of the value. Whether the text is valid for the dtype is
            left to data_adapter.validate_python.
        """
        return [build_data_dictionary(self._config, line_text)]
