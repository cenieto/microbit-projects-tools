"""
Reader for a JSON file: a valid JSON document that holds a list of objects.

      [
      {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9},
      {"field1":1798101740,"field2":22,"field3":1012,"field4":51,"field5":3.9}
      ]

The file is read once, when the reader is created. Nothing else is accepted: text
around the list, a trailing comma, a value that is not an object... all raise a
JsonFileFormatError that says where the problem is, so the file is fixed instead of
guessed. For a file with one JSON object per line, see json_log.py.

Each call to get() returns the values of the next object as Data items, one per key.
Which kind of Data each one is (DataInteger for a whole number, DataFloat for any other
number, DataString for a text) is left to data_adapter.validate_python, which decides it
from the type of the value; a value that is not valid Data (a bool, null, a list, NaN)
becomes a DataError.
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


class JsonFileReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the JsonFileReader.
    """

    reader_type: Literal["json_file"] = "json_file"
    file_path: Path = Field(
        ...,
        description="Path to the JSON file that holds a list of objects.",
    )


class JsonFileReader(JsonObjectsReaderBase):
    """
    Reader that goes over the objects of a JSON file and returns the values of one per
    call.
    """

    def __init__(
        self,
        config: JsonFileReaderConfig,
    ) -> None:
        """
        Initializes the JsonFileReader with the given configuration and reads the file.

        Args:
            config: The configuration for the JsonFileReader.

        Raises:
            OSError: If the file cannot be read.
            JsonFileFormatError: If the file is not a valid JSON list of objects.
        """
        super().__init__(config, load_objects_of_json_file(config.file_path))


def load_objects_of_json_file(file_path: Path) -> list[dict[str, Any]]:
    """
    Reads a JSON file and returns the objects of its list, in order.

    Args:
        file_path: The file to read.

    Raises:
        OSError: If the file cannot be read.
        JsonFileFormatError: If the file is not a valid JSON list of objects.
    """
    file_text = file_path.read_text(encoding="utf-8-sig")
    json_list = parse_json_list_text(file_text)
    return find_objects_of_json_list(json_list)


def parse_json_list_text(file_text: str) -> list[Any]:
    """
    Returns the list that a text of JSON holds.

    Raises:
        JsonFileFormatError: If the text is not valid JSON or it is not a list.
    """
    try:
        parsed_value = json.loads(file_text)
    except json.JSONDecodeError as error:
        raise JsonFileFormatError(error.msg, error.lineno) from None
    is_json_list = isinstance(parsed_value, list)
    if not is_json_list:
        raise JsonFileFormatError("the file must hold a list of objects")
    return cast(list[Any], parsed_value)


def find_objects_of_json_list(json_list: list[Any]) -> list[dict[str, Any]]:
    """
    Returns the items of a JSON list, which must all be objects.

    Raises:
        JsonFileFormatError: If an item is not an object. The line is not known: the
            decoder does not tell where each item is.
    """
    for item_number, item in enumerate(json_list, start=1):
        is_item_an_object = isinstance(item, dict)
        if not is_item_an_object:
            raise JsonFileFormatError(
                f"item {item_number} of the list is not an object"
            )
    return cast(list[dict[str, Any]], json_list)
