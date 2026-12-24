"""
Reader for the file of serial lines that the MakeCode simulator downloads.

The micro:bit program writes one JSON object per line, for example:

    {"field1":"2026-12-24T09:42:00","field2":21,"field3":1013,"field4":50}

Each call to get() returns the measurements of the next line as DataFloat items. The
file is not modified: the reader remembers how far it has read, so it can also follow
a file that keeps growing.

The line does not have to be clean: the JSON object is taken from the first "{" to the
last "}", so a timestamp or other text around it is ignored, and doubled quotes, as a
CSV export writes them, are accepted. Lines without an object are skipped.

A JSON file with a list of objects, one per line, is read the same way:

    [
    {"field2":21,"field3":1013,"field4":50,"field5":3.9},
    {"field2":22,"field3":1012,"field4":51,"field5":3.9}
    ]

The lines with only "[" or "]" are skipped without a warning.
"""

import asyncio
import json
import logging
import math
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from microbit_projects_tools.models.data import Data, DataError, DataFloat, DataString
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig

log = logging.getLogger(__name__)

SKIPPED_LINE_MESSAGE = "%s, line %d: no JSON object, skipped: %r"
"""Logged, with the path, the line number and the line, for a line without an object."""

JSON_LIST_LINES = ("", "[", "]")
"""Lines skipped without a warning: empty, or the brackets of a JSON list."""


class MakeCodeMeasurement(BaseModel):
    """
    How a name of the JSON object becomes a Data.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(..., description="Key of the Data built from the value.")
    unit: str | None = Field(None, description="Unit of the Data built from the value.")
    is_text: bool = Field(
        False,
        description="True if the value is text (a DataString) instead of a number.",
    )


DEFAULT_MEASUREMENTS: dict[str, MakeCodeMeasurement] = {
    "field2": MakeCodeMeasurement(key="temperature", unit="C"),
    "field3": MakeCodeMeasurement(key="pressure", unit="hPa"),
    "field4": MakeCodeMeasurement(key="humidity_relative", unit="%"),
    "field5": MakeCodeMeasurement(key="battery", unit="V"),
}
"""The keys written by the weather station of microbit-projects: the number of the
ThingSpeak field that each value goes to. Field 1 is the real time of the measurement, as
text in ISO 8601 (2026-12-24T09:42:00)."""


class MakeCodeFileReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the MakeCodeFileReader.
    """

    reader_type: Literal["makecode_file"] = "makecode_file"
    file_path: Path = Field(
        ...,
        description="Path to the file downloaded from the MakeCode console.",
    )
    measurements: dict[str, MakeCodeMeasurement] = Field(
        default_factory=lambda: dict(DEFAULT_MEASUREMENTS),
        min_length=1,
        description="Maps each name of the JSON object to the Data it becomes; other "
        "names are ignored.",
    )


class MakeCodeFileReader(ReaderAbstract[Data]):
    """
    Reader that returns the measurements of one line of a MakeCode serial file per call.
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
            One DataFloat per configured name found in the object, in the order of
            config.measurements; a value that is not a number gives a DataError. An
            empty list if there is no new line yet.

        Raises:
            FileNotFoundError: If the file does not exist.
        """
        measurements = await asyncio.to_thread(self._next_object)
        if measurements is None:
            log.debug("%s: no new lines", self.config.file_path)
            return []
        return self.to_data(measurements)

    def to_data(self, measurements: dict[str, Any]) -> list[Data]:
        """
        Turns the values of a JSON object into Data, following config.measurements.
        """
        return measurements_to_data(measurements, self.config.measurements)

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
                measurements = extract_object(line)
                if measurements is None and not is_complete:
                    return None

                self._offset += len(raw_line)
                self._line_number += 1
                if measurements is not None:
                    return measurements
                if line.strip() not in JSON_LIST_LINES:
                    log.warning(
                        SKIPPED_LINE_MESSAGE,
                        self.config.file_path,
                        self._line_number,
                        line.strip(),
                    )
        return None


def measurements_to_data(
    measurements: dict[str, Any], names: dict[str, MakeCodeMeasurement]
) -> list[Data]:
    """
    Turns the values of a JSON object into Data.

    Args:
        measurements: The JSON object of a line.
        names: Maps each name of the object to the Data it becomes; other names are
            ignored.

    Returns:
        One DataFloat per name found in the object (a DataString if the measurement
        is text), in the order of names; a value that is not a number gives a
        DataError.
    """
    data: list[Data] = []
    for name, measurement in names.items():
        if name not in measurements:
            continue
        if measurement.is_text:
            data.append(
                DataString(
                    key=measurement.key,
                    value=str(measurements[name]),
                    unit=measurement.unit,
                )
            )
            continue
        try:
            number = to_number(measurements[name])
        except ValueError as error:
            data.append(DataError.from_exception(measurement.key, error))
            continue
        data.append(DataFloat(key=measurement.key, value=number, unit=measurement.unit))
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


def to_number(value: Any) -> float:
    """
    Returns the value as a float; numbers written as text, like "21.5", are accepted.

    Raises:
        ValueError: If the value is not a finite number (true and false are not
            numbers).
    """
    number: float | None = None
    if isinstance(value, int | float) and not isinstance(value, bool):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            number = None
    if number is None or not math.isfinite(number):
        raise ValueError(f"not a number: {value!r}")
    return number
