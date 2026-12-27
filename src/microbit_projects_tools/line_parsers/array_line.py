"""
Parser of a line with an array of values separated by commas, such as "21.5,1013,3.9".
"""

from collections.abc import Sequence

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import (
    Data,
    DataInfo,
    build_data_or_report_error,
)

ARRAY_SEPARATOR = ","


class ArrayLineParser(LineParserBase):
    """
    Parser of lines whose values are separated by commas; the position of each value
    gives its configuration.
    """

    def __init__(self, data_configs: Sequence[DataInfo]) -> None:
        """
        Initializes the parser.

        Args:
            data_configs: The key, the dtype and the units of each value, in the order
                in which the values come in the line. The line must have exactly one
                value per configuration.
        """
        self._data_configs: list[DataInfo] = list(data_configs)

    def parse_line(self, line_text: str) -> list[Data]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            One Data per value, in the order of the line; a DataError for each value
            that is not valid for its dtype.

        Raises:
            LineFormatError: If the number of values is not the number of configurations.
        """
        values_text = [
            value_text.strip() for value_text in line_text.split(ARRAY_SEPARATOR)
        ]
        raise_if_the_number_of_values_is_wrong(values_text, len(self._data_configs))
        return [
            build_data_or_report_error(data_config, value_text)
            for data_config, value_text in zip(self._data_configs, values_text)
        ]


def raise_if_the_number_of_values_is_wrong(
    values_text: list[str], expected_number_of_values: int
) -> None:
    """
    Checks that a line has as many values as configurations.

    Args:
        values_text: The text of each value of the line.
        expected_number_of_values: The number of configurations.

    Raises:
        LineFormatError: If the numbers are different; the message gives both.
    """
    found_number_of_values = len(values_text)
    has_wrong_number_of_values = found_number_of_values != expected_number_of_values
    if has_wrong_number_of_values:
        raise LineFormatError(
            f"expected {expected_number_of_values} values separated by commas, "
            f"found {found_number_of_values}"
        )
