"""
Reader of a text file with one value per line, such as "21.5".
"""

from typing import Literal

from pydantic import Field

from microbit_projects_tools.line_chunkers.line_file_chunkers.file_line import (
    FileLineChunker,
)
from microbit_projects_tools.line_parsers.single_value import SingleValueLineParser
from microbit_projects_tools.models.data import DataInfo, Dtype
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)


class TextFileDataInfo(DataInfo):
    """
    The DataInfo of the values of a text file: the dtype is required, because a line
    does not tell whether "21" is a number or a text.
    """

    dtype: Dtype = Field(..., description="The type of the values of the file.")


class TextFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the TextFileReader.
    """

    reader_type: Literal["text_file"] = "text_file"
    data_config: TextFileDataInfo = Field(
        ..., description="The key, the dtype and the units of the Data."
    )


class TextFileReader(LineFileReaderBase):
    """
    Reader of the values of a text file, one line per call.

    The file is not modified: the reader remembers its position. When get() returns an
    empty list, the file has ended. Every line, also the last one, must end with a line
    ending.
    """

    def __init__(self, config: TextFileReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser.

        Args:
            config: The configuration, with the path of the file and the dtype, the key
                and the units of the values.
        """
        super().__init__(
            config,
            line_chunker=FileLineChunker(config.file_path),
            line_parser=SingleValueLineParser(config.data_config),
        )
