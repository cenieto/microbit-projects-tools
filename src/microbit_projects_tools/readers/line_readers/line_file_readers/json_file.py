"""
Reader of a finished file with one complete JSON object per line, as the MakeCode
console saves them:

    {"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}
    {"field1":1798101740,"field2":22,"field3":1012,"field4":51,"field5":3.9}

For a file that another program is still writing, see json_log.py.
"""

from typing import Literal

from pydantic import Field

from microbit_projects_tools.line_chunkers.line_file_chunkers.file_line import (
    FileLineChunker,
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


class JsonFileReaderConfig(LineFileReaderConfig):
    """
    Configuration class for the JsonFileReader.
    """

    reader_type: Literal["json_file"] = "json_file"
    data_configs: DataInfoList | None = Field(
        None, description=DATA_CONFIGS_DESCRIPTION
    )


class JsonFileReader(LineFileReaderBase):
    """
    Reader of the lines of a finished file, which other programs cannot change while it
    is read. When get() returns an empty list, the file has ended.
    """

    def __init__(self, config: JsonFileReaderConfig) -> None:
        """
        Builds the reader from its chunker and its parser.

        Args:
            config: The configuration, with the data to expect and the path of the file.
        """
        super().__init__(
            config,
            line_chunker=FileLineChunker(config.file_path),
            line_parser=JsonLineParser(config.data_configs),
        )
