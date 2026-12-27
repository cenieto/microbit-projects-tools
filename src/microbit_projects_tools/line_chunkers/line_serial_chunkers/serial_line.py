"""
Line chunker of a serial port, e.g. the USB port of the micro:bit.
"""

from typing import cast

import serial

from microbit_projects_tools.line_chunkers.abcs import (
    LINE_ENDING,
    LineChunkerBase,
    decode_complete_lines,
)

WRITE_TIMEOUT_IN_SECONDS = 1.0
"""How long write_line() waits if the device at the port does not take the text."""


class SerialLineChunker(LineChunkerBase):
    """
    Gives the lines that have arrived at a serial port.

    The port stays open from the first get_lines() to close(), because what arrives
    while it is closed is lost. Each get_lines() takes everything that has arrived, so
    the buffer of the port never grows; a line that is still arriving is kept for the
    next call. An empty list means that no complete line has arrived.
    """

    def __init__(self, port_name: str, baud_rate: int) -> None:
        """
        Initializes the chunker; the port is opened by the first get_lines().

        Args:
            port_name: The name of the port, e.g. COM3.
            baud_rate: The speed of the port.
        """
        self._port_name = port_name
        self._baud_rate = baud_rate
        self._open_port: serial.Serial | None = None
        self._unfinished_line = b""

    def get_lines(self) -> list[str]:
        """
        Takes everything that has arrived at the port, opening it if needed.

        Returns:
            The lines that are complete; an empty list if there are none.

        Raises:
            serial.SerialException: If the port does not exist, was unplugged or is in
                use, e.g. by MakeCode in the browser.
        """
        everything_received = self._unfinished_line + self._read_waiting_bytes()
        text_of_complete_lines, line_ending, self._unfinished_line = (
            everything_received.rpartition(LINE_ENDING)
        )
        return decode_complete_lines(text_of_complete_lines + line_ending)

    def write_line(self, line_text: str) -> None:
        """
        Writes a line to the port, for the device at the other end, opening it if needed.

        Args:
            line_text: The text of the line, without its line ending.

        Raises:
            serial.SerialException: If the port cannot be opened or does not take the
                text.
        """
        self._get_open_port().write(line_text.encode() + LINE_ENDING)

    def close(self) -> None:
        """
        Closes the port, if it is open, and forgets the line that was arriving.
        """
        self._unfinished_line = b""
        is_port_open = self._open_port is not None
        if is_port_open:
            cast(serial.Serial, self._open_port).close()
            self._open_port = None

    def _read_waiting_bytes(self) -> bytes:
        """
        Returns the bytes that are waiting at the port, without waiting for more.
        """
        open_port = self._get_open_port()
        waiting_byte_count = open_port.in_waiting
        has_waiting_bytes = waiting_byte_count > 0
        if has_waiting_bytes:
            return bytes(open_port.read(waiting_byte_count))
        return b""

    def _get_open_port(self) -> serial.Serial:
        """
        Returns the port, after opening it if it was closed.
        """
        is_port_closed = self._open_port is None
        if is_port_closed:
            self._open_port = serial.Serial(
                self._port_name,
                self._baud_rate,
                timeout=0,
                write_timeout=WRITE_TIMEOUT_IN_SECONDS,
            )
        return cast(serial.Serial, self._open_port)
