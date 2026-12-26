"""
Reader of a log with one value per line, such as "21.5", to which another program may
still be adding lines.
"""

from typing import Literal

from pydantic import Field

from microbit_projects_tools.line_parsers.single_value import SingleValueLineParser
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.abcs import (
    LogFileReaderBase,
)


class SingleValueLogFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the SingleValueLogFileReader.
    """

    reader_type: Literal["single_value_log_file"] = "single_value_log_file"
    data_config: TextFileDataInfo = Field(
        ..., description="The key, the dtype and the units of the Data."
    )


class SingleValueLogFileReader(LogFileReaderBase):
    """
    Reader of a log with one value per line.
    """

    def __init__(self, config: SingleValueLogFileReaderConfig) -> None:
        """
        Builds the reader with its parser.

        Args:
            config: The configuration, with the path of the file and what is known of
                its values.
        """
        super().__init__(config, line_parser=SingleValueLineParser(config.data_config))
