"""
Parser of a line with one complete JSON object, as the micro:bit writes them:

    {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}
"""

import json
from collections.abc import Mapping
from typing import Any, cast

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.models.data import (
    Data,
    DataInfo,
    build_data_or_report_error,
)
from microbit_projects_tools.readers.abcs import SingleDataReaderAbstractConfig


class JsonLineParser(LineParserBase):
    """
    Parser of lines that hold a JSON object and nothing else.

    Text around the object, doubled quotes as a CSV export writes them, a comma at the
    end, a list, two objects... are errors: the line is not guessed.
    """

    def __init__(
        self, data_configs: list[SingleDataReaderAbstractConfig] | None = None
    ) -> None:
        """
        Args:
            data_configs: The key, the dtype and the units of each value; the object
                must have exactly these keys, in any order. None to accept any key: the
                dtype comes from the type of each value and there are no units.
        """
        self._data_config_by_key: dict[str, SingleDataReaderAbstractConfig] | None
        accepts_any_key = data_configs is None
        if accepts_any_key:
            self._data_config_by_key = None
        else:
            self._data_config_by_key = {
                data_config.key: data_config
                for data_config in cast(
                    list[SingleDataReaderAbstractConfig], data_configs
                )
            }

    def parse_line(self, line_text: str) -> list[Data]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            One Data per key of the object, in the order of the line; a DataError for
            each value that is not valid.

        Raises:
            LineFormatError: If the line is not a whole JSON object, or its keys are
                not those of the configurations.
        """
        json_object = parse_json_object(line_text)
        accepts_any_key = self._data_config_by_key is None
        data_info_by_key: Mapping[str, DataInfo]
        if accepts_any_key:
            data_info_by_key = {
                json_key: DataInfo(key=json_key) for json_key in json_object
            }
        else:
            data_info_by_key = cast(
                dict[str, SingleDataReaderAbstractConfig], self._data_config_by_key
            )
            raise_if_keys_are_different(set(json_object), set(data_info_by_key))
        return [
            build_data_or_report_error(data_info_by_key[json_key], json_value)
            for json_key, json_value in json_object.items()
        ]


def parse_json_object(line_text: str) -> dict[str, Any]:
    """
    Returns the JSON object that a line holds.

    Args:
        line_text: The line, without its line ending.

    Raises:
        LineFormatError: If the line is not a whole JSON object.
    """
    try:
        parsed_value = json.loads(line_text)
    except json.JSONDecodeError as error:
        raise LineFormatError(error.msg) from None
    is_json_object = isinstance(parsed_value, dict)
    if not is_json_object:
        raise LineFormatError("the line is not a JSON object")
    return cast(dict[str, Any], parsed_value)


def raise_if_keys_are_different(keys_found: set[str], keys_expected: set[str]) -> None:
    """
    Checks that a JSON object has exactly the keys that were expected.

    Args:
        keys_found: The keys of the object.
        keys_expected: The keys of the configurations.

    Raises:
        LineFormatError: If a key is missing or is not expected; the message says which.
    """
    has_different_keys = keys_found != keys_expected
    if has_different_keys:
        missing_keys = sorted(keys_expected - keys_found)
        unexpected_keys = sorted(keys_found - keys_expected)
        raise LineFormatError(
            f"wrong keys: missing {missing_keys}, not expected {unexpected_keys}"
        )
