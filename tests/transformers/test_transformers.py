import asyncio

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import Data, DataError, DataFloat, DataString
from microbit_projects_tools.transformers.abcs import (
    TransformerAbstractConfig,
    TransformerBase,
)
from microbit_projects_tools.transformers.identity import (
    IdentityTransformer,
    IdentityTransformerConfig,
)


class UpperTransformer(TransformerBase):
    """Upper-cases string values; fails on anything else."""

    async def _transform(self, item: Data) -> Data:
        if not isinstance(item, DataString):
            raise TypeError(f"cannot upper-case {item.dtype}")
        return DataString(key=item.key, value=item.value.upper(), units=item.units)


def cycle() -> list[Data]:
    return [
        DataString(key="letter", value="a"),
        DataFloat(key="temperature", value=21.5, units="C"),
        DataError.from_exception("letter", EOFError("empty")),
        DataString(key="letter", value="b"),
    ]


def test_identity_returns_same_objects() -> None:
    data = cycle()
    transformer = IdentityTransformer(IdentityTransformerConfig(key="letter"))

    result = asyncio.run(transformer.transform(data))

    assert result == data
    assert all(after is before for after, before in zip(result, data, strict=True))


def test_only_items_with_key_are_transformed_in_place() -> None:
    transformer = UpperTransformer(TransformerAbstractConfig(key="letter"))

    result = asyncio.run(transformer.transform(cycle()))

    assert [(item.key, item.value) for item in result] == [
        ("letter", "A"),
        ("temperature", 21.5),
        ("letter", "empty"),
        ("letter", "B"),
    ]


def test_data_error_is_not_transformed() -> None:
    data = cycle()
    transformer = UpperTransformer(TransformerAbstractConfig(key="letter"))

    result = asyncio.run(transformer.transform(data))

    assert result[2] is data[2]


def test_failed_transform_becomes_data_error() -> None:
    transformer = UpperTransformer(TransformerAbstractConfig(key="temperature"))

    result = asyncio.run(transformer.transform(cycle()))

    error = result[1]
    assert isinstance(error, DataError)
    assert (error.key, error.error_type, error.value) == (
        "temperature",
        "TypeError",
        "cannot upper-case float",
    )
    assert isinstance(result[0], DataString)


def test_key_is_required() -> None:
    with pytest.raises(ValidationError):
        IdentityTransformerConfig()  # type: ignore[call-arg]
