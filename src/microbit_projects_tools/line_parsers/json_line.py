"""
Parser of a line with one complete JSON object, as the micro:bit writes them:

    {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}
"""

import json
from typing import Any, cast

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.abcs import LineParserBase


class JsonLineParser(LineParserBase):
    """
    Parser of lines that hold a JSON object and nothing else.

    Text around the object, doubled quotes as a CSV export writes them, a comma at the
    end, a list, two objects... are errors: the line is not guessed.
    """

    def parse_line(self, line_text: str) -> list[dict[str, Any]]:
        """
        Parses a line.

        Args:
            line_text: The line, without its line ending.

        Returns:
            One dictionary per key of the object, e.g. {"key": "field2", "value": 21}.
            They have no dtype: data_adapter.validate_python decides it from the type
            of each value.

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
        json_object = cast(dict[str, Any], parsed_value)
        return [
            {"key": json_key, "value": json_value}
            for json_key, json_value in json_object.items()
        ]
