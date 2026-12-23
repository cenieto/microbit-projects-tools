import asyncio
from collections.abc import Sequence
from typing import Annotated, Any, Literal

from pydantic import Field

from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig
from microbit_projects_tools.readers.makecode_file import MakeCodeFileReaderConfig
from microbit_projects_tools.readers.serial_port import SerialPortReaderConfig
from microbit_projects_tools.readers.simulated import (
    SimulatedHumidityReaderConfig,
    SimulatedPressureReaderConfig,
    SimulatedTemperatureReaderConfig,
)
from microbit_projects_tools.readers.text_file import TextFileReaderConfig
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
    TextFileReaderConfig
    | MakeCodeFileReaderConfig
    | SerialPortReaderConfig
    | TimestampReaderConfig
    | SimulatedTemperatureReaderConfig
    | SimulatedPressureReaderConfig
    | SimulatedHumidityReaderConfig
    | SequenceReaderConfig,
    Field(discriminator="reader_type"),
]

SequenceReaderConfig.model_rebuild()


class SequenceReader(ReaderAbstract[Data]):
    """
    Reader that calls several readers concurrently and returns all their data.
    """

    def __init__(
        self,
        config: SequenceReaderConfig,
        readers: Sequence[ReaderAbstract[Data]],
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
            if isinstance(result, Exception):
                data.append(DataError.from_exception(reader_key(reader), result))
            elif isinstance(result, BaseException):
                raise result
            else:
                data.extend(result)
        return data


def reader_key(reader: ReaderAbstract[Any]) -> str:
    """
    Returns the key used in the DataError of a failed reader: the key of its
    configuration if it has one, otherwise its reader_type.
    """
    key = getattr(reader.config, "key", None)
    return key if isinstance(key, str) else reader.config.reader_type
