"""
Reader of the lines that the micro:bit writes to its USB serial port.

The micro:bit program writes one JSON object per line, as in json_file.py. Each call to
get() takes everything that has arrived at the port since the last call and keeps only
the LAST complete line: if several arrived, the older ones are out of date. If no
complete line arrived, the result is empty and nothing is uploaded.
"""

import asyncio
from typing import Any, Literal

import serial
from pydantic import Field

from microbit_projects_tools.line_chunkers.serial_line import SerialLineChunker
from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.json_line import JsonLineParser
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.line_reader import LineReaderBase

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


class SerialPortReader(LineReaderBase):
    """
    Reader that returns the values of the last line received at a serial port.

    Unlike the readers of files, it skips the lines that are wrong: the first one after
    opening the port usually arrives cut.
    """

    def __init__(self, config: SerialPortReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser; the port is opened by the
        first get().

        Args:
            config: The configuration, with the name and the speed of the port.
        """
        super().__init__(
            config,
            line_chunker=SerialLineChunker(config.port, config.baud_rate),
            line_parser=JsonLineParser(),
        )

    async def _get_data(self) -> list[dict[str, Any]]:
        """
        Takes everything that arrived at the port and parses the last line.

        Returns:
            The dictionaries of the last complete line that is right; an empty list if
            there is none. If the port cannot be read, the dictionary of a DataError
            with the key SERIAL_PORT_KEY; the port is closed, to open it again on the
            next call.
        """
        try:
            lines_received = await asyncio.to_thread(self._line_chunker.get_lines)
        except (serial.SerialException, OSError) as error:
            self.close()
            return [build_dictionary_of_port_error(error)]
        return self._parse_last_line_that_is_right(lines_received)

    def _parse_last_line_that_is_right(
        self, lines_received: list[str]
    ) -> list[dict[str, Any]]:
        """
        Returns the dictionaries of the last line that can be parsed.

        Args:
            lines_received: The complete lines, in the order in which they arrived.
        """
        for line_text in reversed(lines_received):
            try:
                return self._line_parser.parse_line(line_text)
            except LineFormatError:
                continue
        return []


def build_dictionary_of_port_error(error: Exception) -> dict[str, Any]:
    """
    Returns the dictionary of the DataError that tells that the port failed.

    Args:
        error: What happened when the port was opened or read.
    """
    return {
        "dtype": "error",
        "key": SERIAL_PORT_KEY,
        "value": str(error),
        "error_type": type(error).__name__,
    }
