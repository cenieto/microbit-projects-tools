"""
Reader for a file of measurements written in JSON, such as the ones that the MakeCode
simulator downloads.

The file is complete when the program starts: it is read once, when the reader is
created, and it is not followed if it grows. It must be valid JSON, in one of these two forms, which are not mixed:

* A JSON list of objects, as in a file of its own:

      [
      {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9},
      {"field1":1798101740,"field2":22,"field3":1012,"field4":51,"field5":3.9}
      ]

* JSON objects one after another, separated only by white space, as the MakeCode
  console writes them (usually one per line, but the lines do not matter):

      {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}
      {"field1":1798101740,"field2":22,"field3":1012,"field4":51,"field5":3.9}

Nothing else is accepted: text around an object, doubled quotes as a CSV
export writes them, a trailing comma... all raise a JsonFileFormatError that says where
the problem is, so the file is fixed instead of guessed.

The reader goes over the objects of the file, not over its lines. Each call to get()
returns the values of the next object as Data items, one per key, with the key as it is
written. Which kind of Data each one is (DataInteger for a whole number, DataFloat for
any other number, DataString for a text) is left to data_adapter.validate_python, which
decides it from the type of the value; a value that is not valid Data (a bool, null, a
list, NaN) becomes a DataError. The reader knows nothing of what the keys mean. When
every object has been returned, get() returns an empty list. The file is not modified.
"""

import json
import logging
import re
from collections import deque
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import Field

from microbit_projects_tools.readers.abcs import (
    DataReaderBase,
    ReaderAbstractConfig,
)

log = logging.getLogger(__name__)


class JsonFileFormatError(ValueError):
    """
    The file is not valid JSON in one of the forms the reader accepts.
    """

    def __init__(self, message: str, line_number: int | None = None):
        """
        Args:
            message: What is wrong, in English.
            line_number: The line of the file where it is wrong, starting at 1; None if
                it is not known.
        """
        super().__init__(message)
        self.line_number = line_number


class JsonFileReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the JsonFileReader.
    """

    reader_type: Literal["json_file"] = "json_file"
    file_path: Path = Field(
        ...,
        description="Path to the file with a JSON list of objects or JSON objects in a row.",
    )


class JsonFileReader(DataReaderBase):
    """
    Reader that goes over the JSON objects of a file and returns the values of one per
    call.
    """

    def __init__(
        self,
        config: JsonFileReaderConfig,
    ):
        """
        Initializes the JsonFileReader with the given configuration and reads the file.

        Args:
            config: The configuration for the JsonFileReader.

        Raises:
            OSError: If the file cannot be read.
            JsonFileFormatError: If the file is not valid JSON.
        """
        super().__init__(config)
        self.config: JsonFileReaderConfig = config
        self._pending_objects: deque[dict[str, Any]] = deque(
            load_json_objects(config.file_path)
        )

    async def _get_data(
        self,
    ) -> list[dict[str, Any]]:
        """
        Returns the dictionaries of the next object of the file.

        Returns:
            One dictionary per key of the next object, see
            json_object_to_data_dictionaries. An empty list when every object has
            already been returned.
        """
        has_pending_objects = bool(self._pending_objects)
        if has_pending_objects:
            return json_object_to_data_dictionaries(self._pending_objects.popleft())
        log.debug("%s: no more objects", self.config.file_path)
        return []


WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s*")


def load_json_objects(file_path: Path) -> list[dict[str, Any]]:
    """
    Reads the file and returns its JSON objects, in order.

    The file is either one JSON list of objects and nothing else, or JSON objects one
    after another, separated only by white space. The two forms are not mixed.

    Args:
        file_path: The file to read.

    Raises:
        OSError: If the file cannot be read.
        JsonFileFormatError: If the file is not valid JSON in one of those forms.
    """
    file_text = file_path.read_text(encoding="utf-8-sig")
    decoded_values = decode_consecutive_json_values(file_text)
    is_first_value_a_list = bool(decoded_values) and isinstance(
        decoded_values[0][0], list
    )
    if is_first_value_a_list:
        return find_objects_of_file_with_a_list(decoded_values)
    return [
        find_object_of_json_value(json_value, line_number)
        for json_value, line_number in decoded_values
    ]


def decode_consecutive_json_values(file_text: str) -> list[tuple[Any, int]]:
    """
    Decodes the JSON values of a text, written one after another and separated only by
    white space.

    Args:
        file_text: The text to decode.

    Returns:
        Each value with the line of the text where it starts, starting at 1.

    Raises:
        JsonFileFormatError: If something between or after the values is not valid JSON.
    """
    decoder = json.JSONDecoder()
    decoded_values: list[tuple[Any, int]] = []
    position = skip_white_space(file_text, 0)
    has_text_left = position < len(file_text)
    while has_text_left:
        try:
            decoded_value, end_position = decoder.raw_decode(file_text, position)
        except json.JSONDecodeError as error:
            raise JsonFileFormatError(error.msg, error.lineno) from None
        line_number = file_text.count("\n", 0, position) + 1
        decoded_values.append((decoded_value, line_number))
        position = skip_white_space(file_text, end_position)
        has_text_left = position < len(file_text)
    return decoded_values


def skip_white_space(text: str, position: int) -> int:
    """
    Returns the position of the first character that is not white space, starting at
    the given position.
    """
    return WHITESPACE_PATTERN.match(text, position).end()  # type: ignore[union-attr]


def find_objects_of_file_with_a_list(
    decoded_values: list[tuple[Any, int]],
) -> list[dict[str, Any]]:
    """
    Returns the objects of a file whose first value is a list, which must be its only
    value.

    Args:
        decoded_values: The values of the file, each with the line where it starts.

    Raises:
        JsonFileFormatError: If there is something after the list or an item of the
            list is not an object.
    """
    has_something_after_the_list = len(decoded_values) > 1
    if has_something_after_the_list:
        line_number_after_the_list = decoded_values[1][1]
        raise JsonFileFormatError(
            "nothing is allowed after the list", line_number_after_the_list
        )
    return find_objects_of_json_list(decoded_values[0][0])


def find_object_of_json_value(json_value: Any, line_number: int) -> dict[str, Any]:
    """
    Returns a JSON value of a file of objects one after another, which must be an
    object.

    Args:
        json_value: The value.
        line_number: The line of the file where the value starts.

    Raises:
        JsonFileFormatError: If the value is not an object.
    """
    is_json_object = isinstance(json_value, dict)
    if is_json_object:
        return cast(dict[str, Any], json_value)
    raise JsonFileFormatError("expected an object", line_number)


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


def json_object_to_data_dictionaries(
    json_object: dict[str, Any],
) -> list[dict[str, Any]]:
    """
    Turns a JSON object into one dictionary per key, to be instantiated as Data.

    Args:
        json_object: The object, e.g. {"field2": 21, "field5": 3.9}.

    Returns:
        The dictionaries, e.g. [{"key": "field2", "value": 21}, ...]. They have no
        dtype: data_adapter.validate_python decides it from the type of each value.
    """
    return [
        {"key": json_key, "value": json_value}
        for json_key, json_value in json_object.items()
    ]
