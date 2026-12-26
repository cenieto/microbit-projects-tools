"""
Reader of a finished text file with one value per line, such as "21.5".

For a file that another program is still writing, see log/single_value_log_file.py.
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
from microbit_projects_tools.readers.line_readers.line_file_readers.file.abcs import (
    FinishedFileReaderBase,
)


class SingleValueTextFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the SingleValueTextFileReader.
    """

    reader_type: Literal["single_value_text_file"] = "single_value_text_file"
    data_config: TextFileDataInfo = Field(
        ..., description="The key, the dtype and the units of the Data."
    )


class SingleValueTextFileReader(FinishedFileReaderBase):
    """
    Reader of a finished text file with one value per line.
    """

    def __init__(self, config: SingleValueTextFileReaderConfig) -> None:
        """
        Builds the reader with its parser.

        Args:
            config: The configuration, with the path of the file and the dtype, the key
                and the units of the values.
        """
        super().__init__(config, line_parser=SingleValueLineParser(config.data_config))
