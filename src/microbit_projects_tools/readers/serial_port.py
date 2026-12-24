"""
Reader of the lines that the micro:bit writes to its USB serial port.

The micro:bit program writes one JSON object per line, as in json_log.py, and the values become Data in the same way. Each
call to get() takes everything that has arrived at the port since the last call, so the
buffer of the port never grows, and keeps only the LAST complete line: if several
arrived, the older ones are out of date. A line that is still arriving is kept for the
next call. If no complete line arrived, the result is empty and nothing is uploaded.
"""

import asyncio
import json
import logging
from typing import Any, Literal, cast

import serial
from pydantic import Field

from microbit_projects_tools.readers.abcs import DataReaderBase, ReaderAbstractConfig
from microbit_projects_tools.readers.json_objects import (
    json_object_to_data_dictionaries,
)

log = logging.getLogger(__name__)

SERIAL_PORT_KEY = "serial_port"
"""Key of the DataError given when the port cannot be read."""

MICROBIT_BAUD_RATE = 115200
"""The speed of the USB serial port of the micro:bit."""


class SerialPortReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the SerialPortReader.
    """

    reader_type: Literal["serial_port"] = "serial_port"
    port: str = Field(..., min_length=1, description="Name of the port, e.g. COM3.")
    baud_rate: int = Field(MICROBIT_BAUD_RATE, gt=0, description="Speed of the port.")


class SerialPortReader(DataReaderBase):
    """
    Reader that returns the values of the last line received at a serial port.
    """

    def __init__(self, config: SerialPortReaderConfig):
        """
        Initializes the reader; the port is opened by open() or the first get().

        Args:
            config: The configuration for the SerialPortReader.
        """
        super().__init__(config)
        self.config: SerialPortReaderConfig = config
        self._port: serial.Serial | None = None
        self._pending_text = ""

    def open(self) -> None:
        """
        Opens the port, if it is not open.

        Raises:
            serial.SerialException: If the port does not exist or is in use, e.g. by
                MakeCode in the browser.
        """
        is_port_closed = self._port is None
        if is_port_closed:
            self._port = serial.Serial(
                self.config.port, self.config.baud_rate, timeout=0
            )

    def close(self) -> None:
        """
        Closes the port, if it is open.
        """
        is_port_open = self._port is not None
        if is_port_open:
            cast(serial.Serial, self._port).close()
            self._port = None

    async def _get_data(self) -> list[dict[str, Any]]:
        """
        Takes everything that arrived at the port and returns the last line.

        Returns:
            The dictionaries of the last complete line with a JSON object, see
            json_object_to_data_dictionaries; an empty list if there is none. If the
            port cannot be read, the dictionary of a DataError with the key
            SERIAL_PORT_KEY; the port is closed, to open it again on the next call.
        """
        try:
            text = await asyncio.to_thread(self._read_everything)
        except (serial.SerialException, OSError) as error:
            self.close()
            return [
                {
                    "dtype": "error",
                    "key": SERIAL_PORT_KEY,
                    "value": str(error),
                    "error_type": type(error).__name__,
                }
            ]
        json_object = self._take_last_object(text)
        has_no_complete_line = json_object is None
        if has_no_complete_line:
            return []
        return json_object_to_data_dictionaries(cast(dict[str, Any], json_object))

    def _read_everything(self) -> str:
        """
        Reads all the bytes waiting at the port, opening it if needed.
        """
        self.open()
        assert self._port is not None
        waiting_byte_count = self._port.in_waiting
        raw_bytes = self._port.read(waiting_byte_count) if waiting_byte_count else b""
        return raw_bytes.decode("utf-8", errors="replace")

    def _take_last_object(self, text: str) -> dict[str, object] | None:
        """
        Adds the text to what was pending and returns the object of the last complete
        line that has one; the text after the last line ending stays pending.
        """
        *complete_lines, self._pending_text = (self._pending_text + text).split("\n")
        for complete_line in reversed(complete_lines):
            json_object = parse_json_object(complete_line)
            has_found_object = json_object is not None
            if has_found_object:
                return json_object
        return None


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
