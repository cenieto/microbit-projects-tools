"""
Reader for the file of serial lines that the MakeCode simulator downloads.

The micro:bit program writes one JSON object per line, for example:

    {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}

Each call to get() returns the values of the next line as Data items, one per key of the
object: a DataInteger for a whole number and a DataFloat for any other number, with the
key as it is written in the line. The reader knows nothing of what the keys mean. The
file is not modified: the reader remembers how far it has read, so it can also follow
a file that keeps growing.

The line does not have to be clean: the JSON object is taken from the first "{" to the
last "}", so a timestamp or other text around it is ignored, and doubled quotes, as a
CSV export writes them, are accepted. Lines without an object are skipped.

A JSON file with a list of objects, one per line, is read the same way:

    [
    {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9},
    {"field1":1798101740,"field2":22,"field3":1012,"field4":51,"field5":3.9}
    ]

The lines with only "[" or "]" are skipped without a warning.
"""

import asyncio
import json
import logging
import math
from pathlib import Path
from typing import Any, BinaryIO, Literal, cast

from pydantic import Field

from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInteger,
)
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig

log = logging.getLogger(__name__)

SKIPPED_LINE_MESSAGE = "%s, line %d: no JSON object, skipped: %r"
"""Logged, with the path, the line number and the line, for a line without an object."""

JSON_LIST_LINES = ("", "[", "]")
"""Lines skipped without a warning: empty, or the brackets of a JSON list."""


class MakeCodeFileReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the MakeCodeFileReader.
    """

    reader_type: Literal["makecode_file"] = "makecode_file"
    file_path: Path = Field(
        ...,
        description="Path to the file downloaded from the MakeCode console.",
    )


class MakeCodeFileReader(ReaderAbstract[Data]):
    """
    Reader that returns the values of one line of a MakeCode serial file per call.
    """

    def __init__(
        self,
        config: MakeCodeFileReaderConfig,
    ):
        """
        Initializes the MakeCodeFileReader with the given configuration.

        Args:
            config: The configuration for the MakeCodeFileReader.
        """
        super().__init__(config)
        self.config: MakeCodeFileReaderConfig = config
        self._offset = 0
        self._line_number = 0

    async def get(
        self,
    ) -> list[Data]:
        """
        Reads the next line that holds a JSON object.

        Returns:
            The Data of the next line, see json_object_to_data. An empty list if there
            is no new line yet.

        Raises:
            FileNotFoundError: If the file does not exist.
        """
        json_object = await asyncio.to_thread(self._next_object)
        has_no_new_line = json_object is None
        if has_no_new_line:
            log.debug("%s: no new lines", self.config.file_path)
            return []
        return json_object_to_data(cast(dict[str, Any], json_object))

    def _next_object(self) -> dict[str, Any] | None:
        """
        Returns the JSON object of the next line that has one, and moves past it.

        A last line without a line ending is taken only if it holds a valid object;
        otherwise it may still be being written, and it is read again on the next call.
        """
        with self.config.file_path.open("rb") as file:
            self._go_back_to_start_if_file_got_shorter(file)
            file.seek(self._offset)
            return self._read_lines_until_a_json_object(file)

    def _go_back_to_start_if_file_got_shorter(self, file: BinaryIO) -> None:
        """
        Forgets what was read if the file is now shorter than the part already read,
        so it is read again from the beginning.
        """
        file.seek(0, 2)
        has_file_got_shorter = file.tell() < self._offset
        if has_file_got_shorter:
            log.warning("%s got shorter: reading it again", self.config.file_path)
            self._offset = 0
            self._line_number = 0

    def _read_lines_until_a_json_object(self, file: BinaryIO) -> dict[str, Any] | None:
        """
        Reads lines from the current position until one holds a JSON object.

        Lines with no object are skipped (and warned about, unless they are the
        brackets and commas of a JSON list). An incomplete last line without an object
        is left to be read again on the next call.
        """
        while True:
            raw_line = file.readline()
            is_end_of_file = not raw_line
            if is_end_of_file:
                break
            is_line_complete = raw_line.endswith(b"\n")
            line_text = raw_line.decode("utf-8", errors="replace")
            json_object = extract_object(line_text)
            is_object_missing = json_object is None
            may_still_be_written = is_object_missing and not is_line_complete
            if may_still_be_written:
                return None

            self._offset += len(raw_line)
            self._line_number += 1
            if not is_object_missing:
                return json_object
            self._warn_if_line_is_not_part_of_a_json_list(line_text)
        return None

    def _warn_if_line_is_not_part_of_a_json_list(self, line_text: str) -> None:
        """
        Warns that a line without data was skipped, unless it is a bracket or a comma
        of a JSON list.
        """
        stripped_line = line_text.strip()
        is_json_list_punctuation = stripped_line in JSON_LIST_LINES
        if not is_json_list_punctuation:
            log.warning(
                SKIPPED_LINE_MESSAGE,
                self.config.file_path,
                self._line_number,
                stripped_line,
            )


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


def extract_object(line: str) -> dict[str, Any] | None:
    """
    Returns the JSON object in the line, from its first "{" to its last "}".

    Doubled quotes ("" instead of "), as written by a CSV export, are accepted.

    Returns:
        The object, or None if the line has no valid JSON object.
    """
    first_brace_position = line.find("{")
    last_brace_position = line.rfind("}")
    has_no_braces = first_brace_position == -1
    has_closing_brace_before_opening = last_brace_position < first_brace_position
    has_no_object = has_no_braces or has_closing_brace_before_opening
    if has_no_object:
        return None
    candidate = line[first_brace_position : last_brace_position + 1]
    for candidate_text in (candidate, candidate.replace('""', '"')):
        parsed_object = parse_json_object(candidate_text)
        has_found_object = parsed_object is not None
        if has_found_object:
            return parsed_object
    return None


def parse_json_object(text: str) -> dict[str, Any] | None:
    """
    Returns the JSON object written in the text, or None if it is not a JSON object.
    """
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    is_object = isinstance(parsed, dict)
    if is_object:
        return cast(dict[str, Any], parsed)
    return None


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
