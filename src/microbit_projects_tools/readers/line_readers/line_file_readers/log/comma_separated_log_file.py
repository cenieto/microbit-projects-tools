"""
Reader of a log with several values separated by commas in each line, such as
"21.5,1013,50", to which another program may still be adding lines.
"""

from typing import Literal

from pydantic import Field

from microbit_projects_tools.line_chunkers.log_line import LogLineChunker
from microbit_projects_tools.line_parsers.comma_separated import (
    CommaSeparatedLineParser,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    COMMA_SEPARATED_DATA_CONFIGS_DESCRIPTION,
    TextFileDataInfoList,
)


class CommaSeparatedLogFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the CommaSeparatedLogFileReader.
    """

    reader_type: Literal["comma_separated_log_file"] = "comma_separated_log_file"
    data_configs: TextFileDataInfoList = Field(
        ..., description=COMMA_SEPARATED_DATA_CONFIGS_DESCRIPTION
    )


class CommaSeparatedLogFileReader(LineFileReaderBase):
    """
    Reader of the values of a log, one line per call.

    When get() returns an empty list there is nothing new for now; later calls return the
    lines that are added.
    """

    def __init__(self, config: CommaSeparatedLogFileReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser.

        Args:
            config: The configuration, with the path of the file and what is known of
                each value of a line.
        """
        super().__init__(
            config,
            line_chunker=LogLineChunker(config.file_path),
            line_parser=CommaSeparatedLineParser(config.data_configs),
        )
