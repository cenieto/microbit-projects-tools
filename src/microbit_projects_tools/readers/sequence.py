import asyncio
from collections.abc import Sequence
from typing import Annotated, Literal, cast

from pydantic import Field

from microbit_projects_tools.models.data import Data, DataError, DataInfo
from microbit_projects_tools.readers.abcs import (
    ReaderAbstract,
    ReaderAbstractConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.comma_separated_text_file import (
    CommaSeparatedTextFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.json_file import (
    JsonFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.single_value_text_file import (
    SingleValueTextFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.comma_separated_log_file import (
    CommaSeparatedLogFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.json_log import (
    JsonLogReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.single_value_log_file import (
    SingleValueLogFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.serial_port import (
    SerialPortReaderConfig,
)
from microbit_projects_tools.readers.simulated import (
    SimulatedHumidityReaderConfig,
    SimulatedPressureReaderConfig,
    SimulatedTemperatureReaderConfig,
)
from microbit_projects_tools.readers.timestamp import TimestampReaderConfig


class SequenceReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the SequenceReader.
    """

    reader_type: Literal["sequence"] = "sequence"
    readers: list["ReaderConfig"] = Field(
        ...,
        min_length=1,
        description="Configuration of each reader in the sequence; may contain sequences.",
    )


# Every reader configuration class goes in this union; reader_type picks the class.
ReaderConfig = Annotated[
    SingleValueTextFileReaderConfig
    | SingleValueLogFileReaderConfig
    | CommaSeparatedTextFileReaderConfig
    | CommaSeparatedLogFileReaderConfig
    | JsonFileReaderConfig
    | JsonLogReaderConfig
    | SerialPortReaderConfig
    | TimestampReaderConfig
    | SimulatedTemperatureReaderConfig
    | SimulatedPressureReaderConfig
    | SimulatedHumidityReaderConfig
    | SequenceReaderConfig,
    Field(discriminator="reader_type"),
]

SequenceReaderConfig.model_rebuild()


class SequenceReader(ReaderAbstract):
    """
    Reader that calls several readers concurrently and returns all their data.
    """

    def __init__(
        self,
        config: SequenceReaderConfig,
        readers: Sequence[ReaderAbstract],
    ):
        """
        Initializes the SequenceReader.

        Args:
            config: The configuration for the SequenceReader.
            readers: The readers built from config.readers, in the same order.
        """
        super().__init__(config)
        self.config: SequenceReaderConfig = config
        self.readers = list(readers)

    async def get(
        self,
    ) -> list[Data]:
        """
        Calls every reader concurrently.

        A reader that raises an Exception does not stop the others: its place in the
        result holds a DataError instead.

        Returns:
            The data of every reader, in the order of the readers; the data of a nested
            sequence is inserted in place, so the result is a flat list.

        Raises:
            BaseException: Exceptions that are not an Exception subclass, such as
                asyncio.CancelledError or KeyboardInterrupt, are raised again.
        """
        results = await asyncio.gather(
            *(reader.get() for reader in self.readers),
            return_exceptions=True,
        )

        data: list[Data] = []
        for reader, result in zip(self.readers, results, strict=True):
            is_failure_to_report = isinstance(result, Exception)
            is_interruption_to_raise = isinstance(result, BaseException)
            if is_failure_to_report:
                data.append(
                    DataError.from_exception(
                        reader_key(reader), cast(Exception, result)
                    )
                )
            elif is_interruption_to_raise:
                raise cast(BaseException, result)
            else:
                data.extend(cast(list[Data], result))
        return data


def reader_key(reader: ReaderAbstract) -> str:
    """
    Returns the key used in the DataError of a failed reader: the key of its Data if it
    produces a single one, otherwise its reader_type.

    Args:
        reader: The reader that failed.
    """
    data_config = getattr(reader.config, "data_config", None)
    produces_a_single_data = isinstance(data_config, DataInfo)
    if produces_a_single_data:
        return cast(DataInfo, data_config).key
    return reader.config.reader_type
