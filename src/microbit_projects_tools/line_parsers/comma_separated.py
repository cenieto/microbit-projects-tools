"""
Parser of a line with several values separated by commas, such as "21.5,1013,50".
"""

from collections.abc import Sequence

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import (
    Data,
    DataInfo,
    build_data_or_report_error,
)

VALUE_SEPARATOR = ","


class CommaSeparatedLineParser(LineParserBase):
    """
    Parser of lines whose values are told apart only by their position.

    Every comma separates two values: a value cannot hold one, not even in quotes. The
    spaces around a value are ignored.
    """

    def __init__(self, data_configs: Sequence[DataInfo]) -> None:
        """
        Args:
            data_configs: The key, the dtype and the units of each value, in the order
                of the line.
        """
        self._data_configs = data_configs

    def parse_line(self, line_text: str) -> list[Data]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            One Data per value, in the order of the line; a DataError for each value
            that is not valid for its dtype.

        Raises:
            LineFormatError: If the line does not have one value per data_config.
        """
        value_texts = line_text.split(VALUE_SEPARATOR)
        is_number_of_values_right = self._has_one_value_per_data_config(value_texts)
        if not is_number_of_values_right:
            raise LineFormatError(
                f"the line has {len(value_texts)} values and data_configs has "
                f"{len(self._data_configs)}"
            )
        return [
            build_data_or_report_error(data_config, value_text.strip())
            for data_config, value_text in zip(
                self._data_configs, value_texts, strict=True
            )
        ]

    def _has_one_value_per_data_config(self, value_texts: list[str]) -> bool:
        """
        Tells whether the line has as many values as the configuration.
        """
        return len(value_texts) == len(self._data_configs)
