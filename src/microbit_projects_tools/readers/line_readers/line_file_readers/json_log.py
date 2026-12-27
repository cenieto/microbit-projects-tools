"""
Reader of a log with one complete JSON object per line, to which another program may
still be adding lines. The lines are like those of json_file.py.
"""

from typing import Literal

from pydantic import Field

from microbit_projects_tools.line_chunkers.line_file_chunkers.log_line import (
    LogLineChunker,
)
from microbit_projects_tools.line_parsers.json_line import JsonLineParser
from microbit_projects_tools.readers.line_readers.data_configs import (
    DATA_CONFIGS_DESCRIPTION,
    DataInfoList,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)


class JsonLogReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the JsonLogReader.
    """

    reader_type: Literal["json_log"] = "json_log"
    data_configs: DataInfoList | None = Field(
        None, description=DATA_CONFIGS_DESCRIPTION
    )


class JsonLogReader(LineFileReaderBase):
    """
    Reader of the lines of a log. When get() returns an empty list there is nothing new
    for now; later calls return the lines that are added.
    """

    def __init__(self, config: JsonLogReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser.

        Args:
            config: The configuration, with the data to expect and the path of the log.
        """
        super().__init__(
            config,
            line_chunker=LogLineChunker(config.file_path),
            line_parser=JsonLineParser(config.data_configs),
        )
