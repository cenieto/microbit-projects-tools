"""
Reader of the lines that the micro:bit writes to its USB serial port.

The micro:bit program writes one JSON object per line, as in makecode_file.py. Each
call to get() takes everything that has arrived at the port since the last call, so the
buffer of the port never grows, and keeps only the LAST complete line: if several
arrived, the older ones are out of date. A line that is still arriving is kept for the
next call. If no complete line arrived, the result is empty and nothing is uploaded.
"""

import asyncio
import logging
from typing import Literal

import serial
from pydantic import Field

from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig
from microbit_projects_tools.readers.makecode_file import (
    MakeCodeMeasurement,
    extract_object,
    measurements_to_data,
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
    measurements: dict[str, MakeCodeMeasurement] = Field(
        ...,
        min_length=1,
        description="Maps each name of the JSON object to the Data it becomes; other "
        "names are ignored.",
    )


class SerialPortReader(ReaderAbstract[Data]):
    """
    Reader that returns the measurements of the last line received at a serial port.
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
        if self._port is None:
            self._port = serial.Serial(
                self.config.port, self.config.baud_rate, timeout=0
            )

    def close(self) -> None:
        """
        Closes the port, if it is open.
        """
        if self._port is not None:
            self._port.close()
            self._port = None

    async def get(self) -> list[Data]:
        """
        Takes everything that arrived at the port and returns the last line.

        Returns:
            The measurements of the last complete line with a JSON object, see
            measurements_to_data; an empty list if there is none. If the port cannot
            be read, a DataError with the key SERIAL_PORT_KEY; the port is closed, to
            open it again on the next call.
        """
        try:
            text = await asyncio.to_thread(self._read_everything)
        except (serial.SerialException, OSError) as error:
            self.close()
            return [DataError.from_exception(SERIAL_PORT_KEY, error)]
        measurements = self._take_last_object(text)
        if measurements is None:
            return []
        return measurements_to_data(measurements, self.config.measurements)

    def _read_everything(self) -> str:
        """
        Reads all the bytes waiting at the port, opening it if needed.
        """
        self.open()
        assert self._port is not None
        waiting = self._port.in_waiting
        raw = self._port.read(waiting) if waiting else b""
        return raw.decode("utf-8", errors="replace")

    def _take_last_object(self, text: str) -> dict[str, object] | None:
        """
        Adds the text to what was pending and returns the object of the last complete
        line that has one; the text after the last line ending stays pending.
        """
        *complete_lines, self._pending_text = (self._pending_text + text).split("\n")
        for line in reversed(complete_lines):
            measurements = extract_object(line)
            if measurements is not None:
                return measurements
        return None
