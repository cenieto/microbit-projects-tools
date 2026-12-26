"""
Reader of a finished text file with several values separated by commas in each line, such
as "21.5,1013,50".

For a file that another program is still writing, see log/comma_separated_log_file.py.
"""

from typing import Literal

from pydantic import Field

from microbit_projects_tools.line_parsers.comma_separated import (
    CommaSeparatedLineParser,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    COMMA_SEPARATED_DATA_CONFIGS_DESCRIPTION,
    TextFileDataInfoList,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.abcs import (
    FinishedFileReaderBase,
)


class CommaSeparatedTextFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the CommaSeparatedTextFileReader.
    """

    reader_type: Literal["comma_separated_text_file"] = "comma_separated_text_file"
    data_configs: TextFileDataInfoList = Field(
        ..., description=COMMA_SEPARATED_DATA_CONFIGS_DESCRIPTION
    )


class CommaSeparatedTextFileReader(FinishedFileReaderBase):
    """
    Reader of a finished text file with several values per line, separated by commas.
    """

    def __init__(self, config: CommaSeparatedTextFileReaderConfig) -> None:
        """
        Builds the reader with its parser.

        Args:
            config: The configuration, with the path of the file and what is known of
                each value of a line.
        """
        super().__init__(
            config, line_parser=CommaSeparatedLineParser(config.data_configs)
        )
