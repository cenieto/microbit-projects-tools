"""
Reader of a text file with an array of values per line, such as "21.5,1013,3.9".
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from microbit_projects_tools.line_chunkers.line_file_chunkers.file_line import (
    FileLineChunker,
)
from microbit_projects_tools.line_parsers.array_line import ArrayLineParser
from microbit_projects_tools.models.data import DataInfo, Dtype
from microbit_projects_tools.readers.line_readers.data_configs import (
    refuse_repeated_keys,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderBase,
    LineFileReaderConfig,
)


class ArrayTextFileDataInfo(DataInfo):
    """
    The DataInfo of one value of an array: the dtype is required, because a value
    does not tell whether "21" is a number or a text.
    """

    dtype: Dtype = Field(..., description="The type of the value.")


ArrayTextFileDataInfoList = Annotated[
    list[ArrayTextFileDataInfo],
    Field(min_length=1),
    AfterValidator(refuse_repeated_keys),
]


class ArrayTextFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the ArrayTextFileReader.
    """

    reader_type: Literal["array_text_file"] = "array_text_file"
    data_configs: ArrayTextFileDataInfoList = Field(
        ...,
        description="The key, the dtype and the units of each value of the line, in "
        "the order in which they come. Each line must have one value per item.",
    )


class ArrayTextFileReader(LineFileReaderBase):
    """
    Reader of the values of a text file, one line per call: each line is an array of
    values separated by commas.

    The file is not modified: the reader remembers its position. When get() returns an
    empty list, the file has ended. Every line, also the last one, must end with a line
    ending.
    """

    def __init__(self, config: ArrayTextFileReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser.

        Args:
            config: The configuration, with the path of the file and the key, the dtype
                and the units of each value.
        """
        super().__init__(
            config,
            line_chunker=FileLineChunker(config.file_path),
            line_parser=ArrayLineParser(config.data_configs),
        )
