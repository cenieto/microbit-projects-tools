"""
Reader for a JSON log: a text file in which each line holds one complete JSON object,
as the MakeCode console writes them.

      {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}
      {"field1":1798101740,"field2":22,"field3":1012,"field4":51,"field5":3.9}

The file is read once, when the reader is created. Empty lines are ignored. Any other
line must be a whole JSON object: text around it, doubled quotes as a CSV export writes
them, a trailing comma, an object spread over several lines... all raise a
JsonFileFormatError with the number of the line, so the file is fixed instead of
guessed. For a JSON document with a list of objects, see json_file.py.

Each call to get() returns the values of the next line as Data items, one per key. The
kind of Data of each one is left to data_adapter.validate_python, as in json_file.py.
"""

import json
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import Field

from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.json_objects import (
    JsonFileFormatError,
    JsonObjectsReaderBase,
)


class JsonLogReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the JsonLogReader.
    """

    reader_type: Literal["json_log"] = "json_log"
    file_path: Path = Field(
        ...,
        description="Path to the file with one JSON object per line.",
    )


class JsonLogReader(JsonObjectsReaderBase):
    """
    Reader that goes over the lines of a JSON log and returns the values of one per
    call.
    """

    def __init__(
        self,
        config: JsonLogReaderConfig,
    ) -> None:
        """
        Initializes the JsonLogReader with the given configuration and reads the file.

        Args:
            config: The configuration for the JsonLogReader.

        Raises:
            OSError: If the file cannot be read.
            JsonFileFormatError: If a line is not a JSON object.
        """
        super().__init__(config, load_objects_of_json_log(config.file_path))


def load_objects_of_json_log(file_path: Path) -> list[dict[str, Any]]:
    """
    Reads a JSON log and returns the object of each line that has one, in order.

    Args:
        file_path: The file to read.

    Raises:
        OSError: If the file cannot be read.
        JsonFileFormatError: If a line is not a JSON object.
    """
    file_text = file_path.read_text(encoding="utf-8-sig")
    json_objects: list[dict[str, Any]] = []
    for line_number, line_text in enumerate(file_text.split("\n"), start=1):
        is_line_empty = not line_text.strip()
        if not is_line_empty:
            json_objects.append(parse_json_object_of_line(line_text, line_number))
    return json_objects


def parse_json_object_of_line(line_text: str, line_number: int) -> dict[str, Any]:
    """
    Returns the JSON object that a line holds.

    Args:
        line_text: The line, without its line ending.
        line_number: The number of the line in the file, starting at 1.

    Raises:
        JsonFileFormatError: If the line is not a whole JSON object.
    """
    try:
        parsed_value = json.loads(line_text)
    except json.JSONDecodeError as error:
        raise JsonFileFormatError(error.msg, line_number) from None
    is_json_object = isinstance(parsed_value, dict)
    if not is_json_object:
        raise JsonFileFormatError("the line is not an object", line_number)
    return cast(dict[str, Any], parsed_value)
