"""
What can be wrong when lines are read from a source.

The chunkers (line_chunkers/), the parsers (line_parsers/) and the readers raise these
errors; messages.describe_file_error turns them into Spanish.
"""


class LineFormatError(ValueError):
    """
    A line does not have the expected structure.
    """

    def __init__(self, message: str, line_number: int | None = None) -> None:
        """
        Args:
            message: What is wrong, in English.
            line_number: The number of the line in its file, starting at 1. A parser
                does not know it: the reader sets it.
        """
        super().__init__(message)
        self.line_number = line_number


class UnfinishedLastLineError(LineFormatError):
    """
    The last line of a file has no line ending.
    """

    def __init__(self) -> None:
        super().__init__("the last line has no line ending")


class LogModifiedError(Exception):
    """
    The part of a log that was already read is not the same any more.
    """
