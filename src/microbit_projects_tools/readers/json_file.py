"""
Reader for a file of measurements written in JSON, such as the ones that the MakeCode
simulator downloads.

The file is complete when the program starts: it is read once and it is not followed
if it grows. It must be valid JSON, in one of these two forms:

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
returns the values of the next object as Data items, one per key: a
DataInteger for a whole number and a DataFloat for any other number, with the key as it
is written. The reader knows nothing of what the keys mean. When every object has been
returned, get() returns an empty list. The file is not modified.
"""

import asyncio
import json
import logging
import math
from collections import deque
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import Field

from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInteger,
)
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig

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


class JsonFileReader(ReaderAbstract[Data]):
    """
    Reader that goes over the JSON objects of a file and returns the values of one per call.
    """

    def __init__(
        self,
        config: JsonFileReaderConfig,
    ):
        """
        Initializes the JsonFileReader with the given configuration.

        Args:
            config: The configuration for the JsonFileReader.
        """
        super().__init__(config)
        self.config: JsonFileReaderConfig = config
        self._pending_objects: deque[dict[str, Any]] | None = None

    async def get(
        self,
    ) -> list[Data]:
        """
        Returns the values of the next object of the file; the file is read on the
        first call.

        Returns:
            The Data of the next object, see json_object_to_data. An empty list when
            every object has already been returned.

        Raises:
            FileNotFoundError: If the file does not exist.
            JsonFileFormatError: If the file is not valid JSON.
        """
        json_object = await asyncio.to_thread(self._take_next_object)
        has_no_more_objects = json_object is None
        if has_no_more_objects:
            log.debug("%s: no more objects", self.config.file_path)
            return []
        return json_object_to_data(cast(dict[str, Any], json_object))

    def _take_next_object(self) -> dict[str, Any] | None:
        """
        Returns the next object that has not been returned yet, reading the file the
        first time; None if there are no more.
        """
        is_file_not_read_yet = self._pending_objects is None
        if is_file_not_read_yet:
            self._pending_objects = deque(load_json_objects(self.config.file_path))
        pending_objects = cast(deque[dict[str, Any]], self._pending_objects)
        has_pending_objects = bool(pending_objects)
        if has_pending_objects:
            return pending_objects.popleft()
        return None


def load_json_objects(file_path: Path) -> list[dict[str, Any]]:
    """
    Reads the file and returns its JSON objects, in order.

    The file is a JSON list of objects if its first character is "[". Otherwise it is a
    sequence of JSON objects separated by white space: commas are put between them and
    the text is wrapped in brackets, so it is read as a list too.

    Args:
        file_path: The file to read.

    Raises:
        OSError: If the file cannot be read.
        JsonFileFormatError: If the file is not valid JSON in one of those forms.
    """
    file_text = file_path.read_text(encoding="utf-8-sig")
    is_json_list = file_text.lstrip().startswith("[")
    if not is_json_list:
        file_text = "[" + insert_commas_between_objects(file_text) + "]"
    return parse_json_list_text(file_text)


def parse_json_list_text(text: str) -> list[dict[str, Any]]:
    """
    Returns the objects of a text that holds a JSON list of objects.

    Raises:
        JsonFileFormatError: If the text is not valid JSON or an item is not an object.
    """
    try:
        parsed_list = json.loads(text)
    except json.JSONDecodeError as error:
        raise JsonFileFormatError(error.msg, error.lineno) from None
    for item_number, item in enumerate(parsed_list, start=1):
        is_item_an_object = isinstance(item, dict)
        if not is_item_an_object:
            raise JsonFileFormatError(
                f"item {item_number} of the list is not an object"
            )
    return cast(list[dict[str, Any]], parsed_list)


def insert_commas_between_objects(text: str) -> str:
    """
    Puts a comma after each JSON object of a text of objects one after another, so
    that, wrapped in brackets, it is a JSON list.

    The braces are counted: "{" adds one and "}" takes one away, and each time the
    count gets back to zero an object has ended. The comma that would end up before
    the closing bracket is not put. The line breaks are not touched, so a line number
    of the result is the line number of the text.

    Args:
        text: The objects, separated only by white space.

    Returns:
        The text with the commas. Whatever is not an object is left as it is, so the
        parsing of the list fails and says where.
    """
    characters_with_commas: list[str] = []
    open_braces_count = 0
    last_comma_index: int | None = None
    for character in text:
        characters_with_commas.append(character)
        open_braces_count += character == "{"
        open_braces_count -= character == "}"
        has_object_ended = open_braces_count == 0 and character == "}"
        if has_object_ended:
            characters_with_commas.append(",")
            last_comma_index = len(characters_with_commas) - 1
    has_final_comma = last_comma_index is not None
    if has_final_comma:
        text_after_final_comma = "".join(
            characters_with_commas[cast(int, last_comma_index) + 1 :]
        )
        is_nothing_after_final_comma = not text_after_final_comma.strip()
        if is_nothing_after_final_comma:
            del characters_with_commas[cast(int, last_comma_index)]
    return "".join(characters_with_commas)


def parse_json_object(text: str) -> dict[str, Any] | None:
    """
    Returns the JSON object written in the text, or None if the whole text is not a
    JSON object.
    """
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    is_object = isinstance(parsed, dict)
    if is_object:
        return cast(dict[str, Any], parsed)
    return None


def json_object_to_data(json_object: dict[str, Any]) -> list[Data]:
    """
    Turns the values of a JSON object into Data, one per key, in the order of the object.

    Args:
        json_object: The JSON object of a line.

    Returns:
        A DataInteger for each whole number and a DataFloat for each other number; a
        value that is not a number gives a DataError with the same key.
    """
    return [
        json_value_to_data(json_key, json_value)
        for json_key, json_value in json_object.items()
    ]


def json_value_to_data(json_key: str, json_value: Any) -> Data:
    """
    Turns one value of a JSON object into Data.

    Args:
        json_key: The key of the value in the object.
        json_value: The value.

    Returns:
        A DataInteger for a whole number, a DataFloat for another number and a
        DataError if the value is not a number.
    """
    try:
        number = to_number(json_value)
    except ValueError as error:
        return DataError.from_exception(json_key, error)
    is_whole_number = isinstance(number, int)
    if is_whole_number:
        return DataInteger(key=json_key, value=cast(int, number))
    return DataFloat(key=json_key, value=number)


def to_number(value: Any) -> int | float:
    """
    Returns the value as an int if it is a whole number and as a float otherwise;
    numbers written as text, like "21.5", are accepted.

    Raises:
        ValueError: If the value is not a finite number (true and false are not
            numbers).
    """
    number: int | float | None = None
    is_boolean = isinstance(value, bool)
    is_text = isinstance(value, str)
    is_numeric_type = isinstance(value, int | float) and not is_boolean
    if is_text:
        number = parse_number_text(value)
    elif is_numeric_type:
        number = value
    is_number_missing = number is None
    is_number_not_finite = is_number_missing or not math.isfinite(cast(float, number))
    if is_number_not_finite:
        raise ValueError(f"not a number: {value!r}")
    return cast(int | float, number)


def parse_number_text(text: str) -> int | float | None:
    """
    Returns the number written in the text, or None if it is not one.
    """
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return None
