from abc import ABC, abstractmethod
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from microbit_projects_tools.models.data import (
    Data,
    DataInfo,
    Dtype,
    validate_data_dictionary_or_report_error,
)


class ReaderAbstractConfig(BaseModel):
    """
    Base configuration class for every reader.

    A field whose value is a reader configuration (or a list of them) is built into a
    reader by the builder and passed to the reader's constructor under the same name,
    unless its name is in fields_that_are_not_built.
    """

    model_config = ConfigDict(extra="forbid")

    fields_that_are_not_built: ClassVar[frozenset[str]] = frozenset()
    """Fields with reader configurations that are only information for the reader."""

    reader_type: str = "abstract"


class SingleDataReaderAbstractConfig(ReaderAbstractConfig, DataInfo):
    """
    Base configuration class for readers that produce a single Data: it says the key,
    the dtype and the units of its Data.
    """

    dtype: Dtype | None = Field(
        None,
        description="The type of the value; None to take it from the value itself.",
    )


class DictDataReaderAbstractConfig(ReaderAbstractConfig):
    """
    Base configuration class for readers that produce one Data per key of a dictionary.
    """

    fields_that_are_not_built: ClassVar[frozenset[str]] = frozenset({"data_configs"})

    data_configs: list[SingleDataReaderAbstractConfig] | None = Field(
        None,
        min_length=1,
        description="The key, the dtype and the units of each Data. The dictionary "
        "must have exactly these keys. None to accept any key and take the dtype from "
        "each value.",
    )

    @field_validator("data_configs")
    @classmethod
    def _refuse_repeated_keys(
        cls, data_configs: list[SingleDataReaderAbstractConfig] | None
    ) -> list[SingleDataReaderAbstractConfig] | None:
        """
        Refuses two configurations for the same key.
        """
        keys = [data_config.key for data_config in data_configs or []]
        has_repeated_keys = len(set(keys)) < len(keys)
        if has_repeated_keys:
            raise ValueError("two data_configs have the same key")
        return data_configs


class ReaderAbstract[T](ABC):
    """
    Abstract base class for readers; T is what get() returns.
    """

    def __init__(
        self,
        config: ReaderAbstractConfig,
    ):
        """
        Initializes the reader with the given configuration.

        Args:
            config: The configuration for the reader.
        """
        self.config = config

    @abstractmethod
    async def get(
        self,
    ) -> list[T]:
        """
        Reads from the source.

        Returns:
            The data read from the source.
        """


class DataReaderAbstract(ReaderAbstract[Data]):
    """
    Abstract base class for readers that produce a single Data.
    """


class DataReaderBase(DataReaderAbstract):
    """
    Base class for the data readers that do not read lines: subclasses implement _get_data, which returns one
    dictionary per Data, and get() instantiates them with data_adapter.validate_python.

    A dictionary has the "key" and the "value", and may have the "units". If it also has
    a "dtype" that is the kind of Data; if not, the kind comes from the type of the
    value. A dictionary that is not valid Data becomes a DataError with its key, so the
    other data of the same read are not lost.
    """

    def __init__(
        self,
        config: ReaderAbstractConfig,
    ):
        """
        Initializes the data reader with the given configuration.

        Args:
            config: The configuration for the data reader.
        """
        super().__init__(config)

    @abstractmethod
    async def _get_data(
        self,
    ) -> list[dict[str, Any]]:
        """
        Reads the source.

        Returns:
            One dictionary per Data read, with what is needed to instantiate it.
        """

    async def get(
        self,
    ) -> list[Data]:
        """
        Reads the source and returns what it has read as validated Data.

        Returns:
            The data read from the source.
        """
        data_dictionaries = await self._get_data()
        return [
            validate_data_dictionary_or_report_error(data_dictionary)
            for data_dictionary in data_dictionaries
        ]
