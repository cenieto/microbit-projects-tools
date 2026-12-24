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
from typing import Any, Literal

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
        if json_object is None:
            log.debug("%s: no new lines", self.config.file_path)
            return []
        return json_object_to_data(json_object)

    def _next_object(self) -> dict[str, Any] | None:
        """
        Returns the JSON object of the next line that has one, and moves past it.

        A last line without a line ending is taken only if it holds a valid object;
        otherwise it may still be being written, and it is read again on the next call.
        """
        with self.config.file_path.open("rb") as file:
            file.seek(0, 2)
            if file.tell() < self._offset:
                log.warning("%s got shorter: reading it again", self.config.file_path)
                self._offset = 0
                self._line_number = 0
            file.seek(self._offset)

            while raw_line := file.readline():
                is_complete = raw_line.endswith(b"\n")
                line = raw_line.decode("utf-8", errors="replace")
                json_object = extract_object(line)
                if json_object is None and not is_complete:
                    return None

                self._offset += len(raw_line)
                self._line_number += 1
                if json_object is not None:
                    return json_object
                if line.strip() not in JSON_LIST_LINES:
                    log.warning(
                        SKIPPED_LINE_MESSAGE,
                        self.config.file_path,
                        self._line_number,
                        line.strip(),
                    )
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
    data: list[Data] = []
    for key, value in json_object.items():
        try:
            number = to_number(value)
        except ValueError as error:
            data.append(DataError.from_exception(key, error))
            continue
        if isinstance(number, int):
            data.append(DataInteger(key=key, value=number))
        else:
            data.append(DataFloat(key=key, value=number))
    return data


def extract_object(line: str) -> dict[str, Any] | None:
    """
    Returns the JSON object in the line, from its first "{" to its last "}".

    Doubled quotes ("" instead of "), as written by a CSV export, are accepted.

    Returns:
        The object, or None if the line has no valid JSON object.
    """
    start = line.find("{")
    end = line.rfind("}")
    if start == -1 or end < start:
        return None
    candidate = line[start : end + 1]
    for text in (candidate, candidate.replace('""', '"')):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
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
    if isinstance(value, str):
        number = parse_number_text(value)
    elif isinstance(value, int | float) and not is_boolean:
        number = value
    if number is None or not math.isfinite(number):
        raise ValueError(f"not a number: {value!r}")
    return number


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
