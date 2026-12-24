from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict, Field

from microbit_projects_tools.models.data import Data, DataError


class TransformerAbstractConfig(BaseModel):
    """
    Base configuration class for every transformer.

    A field whose value is a buildable configuration (or a list of them) is built by the
    builder and passed to the transformer's constructor under the same name.
    """

    model_config = ConfigDict(extra="forbid")

    transformer_type: str = "abstract"
    key: str = Field(..., description="Key of the data the transformer applies to.")


class TransformerAbstract(ABC):
    """
    Abstract base class for transformers: they receive the data of one cycle and return
    the data to hand to the next transformer, or to the senders.
    """

    def __init__(
        self,
        config: TransformerAbstractConfig,
    ):
        """
        Initializes the transformer with the given configuration.

        Args:
            config: The configuration for the transformer.
        """
        self.config = config

    @abstractmethod
    async def transform(
        self,
        data: list[Data],
    ) -> list[Data]:
        """
        Transforms the data of one cycle.

        Args:
            data: The data of the cycle, including DataError items for failed readers.

        Returns:
            The transformed data.
        """


class TransformerBase(TransformerAbstract):
    """
    Base class for transformers that change each Data with the configured key, one at
    a time: subclasses implement _transform.

    Data with another key, and DataError items, are returned unchanged and in place. If
    _transform raises an Exception, the item is replaced by a DataError.
    """

    async def transform(
        self,
        data: list[Data],
    ) -> list[Data]:
        """
        Applies _transform to every Data with the configured key.

        Args:
            data: The data of the cycle.

        Returns:
            The data in the same order, with the matching items transformed.
        """
        transformed_data: list[Data] = []
        for item in data:
            should_be_transformed = item.key == self.config.key and not isinstance(
                item, DataError
            )
            if should_be_transformed:
                transformed_data.append(await self._transform_or_report_error(item))
            else:
                transformed_data.append(item)
        return transformed_data

    async def _transform_or_report_error(self, item: Data) -> Data:
        """
        Transforms the item; if that raises an Exception, returns a DataError instead.
        """
        try:
            return await self._transform(item)
        except Exception as error:  # noqa: BLE001 - any failure becomes a DataError
            return DataError.from_exception(item.key, error)

    @abstractmethod
    async def _transform(
        self,
        item: Data,
    ) -> Data:
        """
        Transforms one Data with the configured key.

        Args:
            item: The data to transform; never a DataError.

        Returns:
            The transformed data.
        """
