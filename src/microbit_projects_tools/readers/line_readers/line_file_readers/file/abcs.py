"""
Base class of the readers of a finished file: the readers of this folder only say how each
line is parsed.
"""

from microbit_projects_tools.line_chunkers.line_file_chunkers.file_line import (
    FileLineChunker,
)
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)


class FinishedFileReaderBase(LineFileReaderBase):
    """
    Reader of the lines of a finished file, one line per call.

    Other programs cannot change the file while it is read, and the reader does not modify
    it: it remembers its position. When get() returns an empty list, the file has ended.
    Every line, also the last one, must end with a line ending.
    """

    def __init__(
        self, config: LineFileReaderConfig, line_parser: LineParserBase
    ) -> None:
        """
        Initializes the reader; nothing is read until the first get().

        Args:
            config: The configuration of the reader, with the path of the file.
            line_parser: Turns each line into Data.
        """
        super().__init__(
            config,
            line_chunker=FileLineChunker(config.file_path),
            line_parser=line_parser,
        )
