import uuid
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    TypeAdapter,
    model_validator,
)

# Types of the values a reader can be configured to produce.
Dtype = Literal["string", "float", "integer"]


class DataBase(BaseModel):
    """
    A single reading. Instances are immutable, and each one gets a new id when it is created.
    """

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    dtype: Dtype | Literal["error"]
    key: str
    unit: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _reject_id(cls, data: Any) -> Any:
        """
        Refuses an id given by the caller: the id is always generated.
        """
        is_dictionary_with_id = isinstance(data, dict) and "id" in data
        if is_dictionary_with_id:
            raise ValueError("id is generated automatically and cannot be set")
        return data


class DataString(DataBase):
    dtype: Literal["string"] = "string"
    value: str


class DataFloat(DataBase):
    dtype: Literal["float"] = "float"
    value: float = Field(allow_inf_nan=False)


class DataInteger(DataBase):
    dtype: Literal["integer"] = "integer"
    value: int


class DataError(DataBase):
    """
    Stands in for the data of a reader that failed.
    """

    dtype: Literal["error"] = "error"
    value: str = Field(..., description="The error message.")
    error_type: str = Field(..., description="The class name of the exception.")

    @classmethod
    def from_exception(cls, key: str, error: BaseException) -> "DataError":
        """
        Builds a DataError for the reader with the given key from the exception it raised.
        """
        return cls(key=key, value=str(error), error_type=type(error).__name__)


def find_dtype_of_data(raw_data: Any) -> str | None:
    """
    Tells which kind of Data a dictionary, or an object that is already Data, is.

    The kind is its "dtype" if it has one. A dictionary without "dtype" gets it from
    the Python type of its "value": "integer" for a whole number, "float" for any other
    number and "string" for a text. A bool, or a value of another type, has none, so it
    is not valid Data.

    Args:
        raw_data: The dictionary, or the Data.

    Returns:
        The dtype, or None if it cannot be known.
    """
    is_dictionary = isinstance(raw_data, dict)
    if not is_dictionary:
        return getattr(raw_data, "dtype", None)
    explicit_dtype = raw_data.get("dtype")
    has_explicit_dtype = explicit_dtype is not None
    if has_explicit_dtype:
        return str(explicit_dtype)
    value = raw_data.get("value")
    is_bool = isinstance(value, bool)
    is_whole_number = isinstance(value, int) and not is_bool
    is_decimal_number = isinstance(value, float)
    is_text = isinstance(value, str)
    if is_whole_number:
        return "integer"
    if is_decimal_number:
        return "float"
    if is_text:
        return "string"
    return None


Data = Annotated[
    Annotated[DataString, Tag("string")]
    | Annotated[DataFloat, Tag("float")]
    | Annotated[DataInteger, Tag("integer")]
    | Annotated[DataError, Tag("error")],
    Discriminator(find_dtype_of_data),
]
data_adapter = TypeAdapter(Data)
