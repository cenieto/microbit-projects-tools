from typing import Literal

from microbit_projects_tools.models.data import Data
from microbit_projects_tools.transformers.abcs import (
    TransformerAbstractConfig,
    TransformerBase,
)


class IdentityTransformerConfig(TransformerAbstractConfig):
    """
    Configuration class for the IdentityTransformer.
    """

    transformer_type: Literal["identity"] = "identity"


class IdentityTransformer(TransformerBase):
    """
    Transformer that returns the data unchanged.
    """

    def __init__(
        self,
        config: IdentityTransformerConfig,
    ):
        """
        Initializes the IdentityTransformer with the given configuration.

        Args:
            config: The configuration for the IdentityTransformer.
        """
        super().__init__(config)
        self.config: IdentityTransformerConfig = config

    async def _transform(
        self,
        item: Data,
    ) -> Data:
        """
        Returns the same data.

        Args:
            item: The data to transform.

        Returns:
            The same object, unchanged.
        """
        return item
