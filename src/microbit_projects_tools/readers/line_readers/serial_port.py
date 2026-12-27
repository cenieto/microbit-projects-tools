"""
Reader of the lines that the micro:bit writes to its USB serial port.

The micro:bit program writes one JSON object per line, as in
line_file_readers/file/json_file.py. Each call to get() takes everything that has arrived at
the port since the last call and keeps only the LAST complete line: if several arrived,
the older ones are out of date. If no complete line arrived, the result is empty and
nothing is uploaded.

The micro:bit has no clock, so the reader also tells it the time of the computer, in lines
like "hora:1798101720". The block "hora real" of the MakeCode extension hora-real (in the
repository microbit-projects-extensions) reads them; other programs ignore them.
"""

import asyncio
import logging
import math
import time
from typing import Literal

import serial
from pydantic import Field

from microbit_projects_tools.line_chunkers.line_serial_chunkers.serial_line import (
    SerialLineChunker,
)
from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.json_line import JsonLineParser
from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig
from microbit_projects_tools.readers.line_readers.data_configs import (
    DATA_CONFIGS_DESCRIPTION,
    DataInfoList,
)

log = logging.getLogger(__name__)

SERIAL_PORT_KEY = "serial_port"
"""Key of the DataError given when the port cannot be read."""

MICROBIT_BAUD_RATE = 115200
"""The speed of the USB serial port of the micro:bit."""


CLOCK_MESSAGE_PREFIX = "hora:"
"""Start of the line with the time; the extension hora-real looks for the same text."""

SECONDS_BETWEEN_CLOCK_MESSAGES = 10.0
"""How often the time is sent: a micro:bit that restarts has forgotten it."""


class SerialPortReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the SerialPortReader.
    """

    reader_type: Literal["serial_port"] = "serial_port"
    port: str = Field(..., min_length=1, description="Name of the port, e.g. COM3.")
    baud_rate: int = Field(MICROBIT_BAUD_RATE, gt=0, description="Speed of the port.")
    data_configs: DataInfoList | None = Field(
        None, description=DATA_CONFIGS_DESCRIPTION
    )


class SerialPortReader(ReaderAbstract):
    """
    Reader that returns the values of the last line received at a serial port.

    It has a line chunker and a line parser, like the readers of files, but it is not a
    LineReaderBase: it does not return every line, only the last one, and it skips the
    lines that are wrong, because the first one after opening the port usually arrives cut.
    """

    def __init__(self, config: SerialPortReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser; the port is opened by the
        first get().

        Args:
            config: The configuration, with the name and the speed of the port.
        """
        super().__init__(config)
        self._line_chunker = SerialLineChunker(config.port, config.baud_rate)
        self._line_parser = JsonLineParser(config.data_configs)
        self._monotonic_time_of_last_clock_message = -math.inf

    def close(self) -> None:
        """
        Closes the port; the time is sent again as soon as it is opened.
        """
        self._line_chunker.close()
        self._monotonic_time_of_last_clock_message = -math.inf

    async def get(self) -> list[Data]:
        """
        Tells the micro:bit the time, takes everything that arrived at the port and
        parses the last line.

        Returns:
            The Data of the last complete line that is right; an empty list if there is
            none. If the port cannot be read, a DataError with the key SERIAL_PORT_KEY;
            the port is closed, to open it again on the next call.
        """
        try:
            lines_received = await asyncio.to_thread(self._exchange_lines)
        except (serial.SerialException, OSError) as error:
            self.close()
            return [DataError.from_exception(SERIAL_PORT_KEY, error)]
        return self._parse_last_line_that_is_right(lines_received)

    def _exchange_lines(self) -> list[str]:
        """
        Sends the time, if it is due, and returns the lines that have arrived.
        """
        self._send_time_of_the_computer_if_due()
        return self._line_chunker.get_lines()

    def _send_time_of_the_computer_if_due(self) -> None:
        """
        Writes the Unix timestamp of now, in seconds, to the port every few seconds.
        """
        monotonic_time = time.monotonic()
        seconds_since_last_message = (
            monotonic_time - self._monotonic_time_of_last_clock_message
        )
        is_clock_message_due = (
            seconds_since_last_message >= SECONDS_BETWEEN_CLOCK_MESSAGES
        )
        if is_clock_message_due:
            unix_timestamp_in_seconds = int(time.time())
            self._line_chunker.write_line(
                f"{CLOCK_MESSAGE_PREFIX}{unix_timestamp_in_seconds}"
            )
            self._monotonic_time_of_last_clock_message = monotonic_time

    def _parse_last_line_that_is_right(self, lines_received: list[str]) -> list[Data]:
        """
        Returns the Data of the last line that can be parsed.

        Args:
            lines_received: The complete lines, in the order in which they arrived.
        """
        for line_text in reversed(lines_received):
            try:
                return self._line_parser.parse_line(line_text)
            except LineFormatError as error:
                log.info("%s: line skipped: %s", self.config.reader_type, error)
        return []
