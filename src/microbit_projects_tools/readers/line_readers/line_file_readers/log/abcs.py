"""
Base class of the readers of a log: the readers of this folder only say how each line is
parsed.
"""

from microbit_projects_tools.line_chunkers.line_file_chunkers.log_line import (
    LogLineChunker,
)
from microbit_projects_tools.line_parsers.abcs import LineParserBase
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)


class LogFileReaderBase(LineFileReaderBase):
    """
    Reader of the lines of a log, one line per call.

    Another program may still be adding lines. When get() returns an empty list there is
    nothing new for now; later calls return the lines that are added.
    """

    def __init__(
        self, config: LineFileReaderConfig, line_parser: LineParserBase
    ) -> None:
        """
        Initializes the reader; nothing is read until the first get().

        Args:
            config: The configuration of the reader, with the path of the log.
            line_parser: Turns each line into Data.
        """
        super().__init__(
            config,
            line_chunker=LogLineChunker(config.file_path),
            line_parser=line_parser,
        )
