"""
Base classes of the line chunkers: the objects that take text out of a source and give
it as complete lines.

A chunker knows how to open its source, how much to read and where it was; it does not
know what the lines mean. That is the work of the line parsers (line_parsers/).

The chunkers of files are in line_file_chunkers/ and the one of the serial port is in
line_serial_chunkers/.
"""

from abc import ABC, abstractmethod

LINE_ENDING = b"\n"


class LineChunkerBase(ABC):
    """
    Takes chunks of data out of a source and gives the complete lines they hold.
    """

    @abstractmethod
    def get_lines(self) -> list[str]:
        """
        Reads a chunk of the source.

        Returns:
            The complete lines of the chunk, without their line endings; empty lines
            are included, so the lines can be counted. An empty list if there is
            nothing to read now.
        """

    @abstractmethod
    def close(self) -> None:
        """
        Releases the source, if it is held. It is opened again by the next get_lines().
        """


def decode_complete_lines(complete_lines: bytes) -> list[str]:
    r"""
    Turns the bytes of complete lines into text.

    Whole lines are decoded, so a character of several bytes is never cut in two. The
    byte order mark that Windows may write at the start is removed, and what is not
    UTF-8 is replaced, for the parser to refuse the line with its number.

    Args:
        complete_lines: The lines; each one, also the last, ends with "\n" or "\r\n".

    Returns:
        The text of each line, without its line ending.
    """
    raw_lines = complete_lines.split(LINE_ENDING)[:-1]
    return [
        raw_line.removesuffix(b"\r").decode("utf-8-sig", errors="replace")
        for raw_line in raw_lines
    ]
