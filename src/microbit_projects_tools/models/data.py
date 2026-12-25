import uuid
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    TypeAdapter,
    ValidationError,
    model_validator,
)

# Types of the values a reader can be configured to produce.
Dtype = Literal["string", "float", "integer"]


class DataInfo(BaseModel):
    """
    What is known about a reading apart from its value.
    """

    key: str
    dtype: Dtype | Literal["error"] | None = Field(
        None,
        description="The type of the value; None to take it from the value itself.",
    )
    units: str | None = None


class DataBase(DataInfo):
    """
    A single reading. Instances are immutable, and each one gets a new id when it is created.
    """

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    dtype: Dtype | Literal["error"]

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


def refuse_bool(value: Any) -> Any:
    """
    Refuses true and false as the value of a number: pydantic would read them as 1 and 0.

    Args:
        value: The value, before it is validated.

    Returns:
        The same value.

    Raises:
        ValueError: If it is a bool.
    """
    is_bool = isinstance(value, bool)
    if is_bool:
        raise ValueError("a bool is not a number")
    return value


class DataString(DataBase):
    dtype: Literal["string"] = "string"
    value: str


class DataFloat(DataBase):
    dtype: Literal["float"] = "float"
    value: Annotated[float, BeforeValidator(refuse_bool)] = Field(allow_inf_nan=False)


class DataInteger(DataBase):
    dtype: Literal["integer"] = "integer"
    value: Annotated[int, BeforeValidator(refuse_bool)]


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


def build_data_dictionary(data_info: DataInfo, value: Any) -> dict[str, Any]:
    """
    Puts together what is known about a reading and its value.

    Args:
        data_info: The key, the units and the dtype, if it is known.
        value: The value that was read.

    Returns:
        A dictionary that data_adapter.validate_python turns into Data. Without a
        dtype, the type of the value decides it, see find_dtype_of_data.
    """
    data_dictionary: dict[str, Any] = {
        "key": data_info.key,
        "units": data_info.units,
        "value": value,
    }
    has_dtype = data_info.dtype is not None
    if has_dtype:
        data_dictionary["dtype"] = data_info.dtype
    return data_dictionary


def validate_data_dictionary_or_report_error(data_dictionary: dict[str, Any]) -> Data:
    """
    Turns a dictionary into Data with data_adapter.validate_python.

    Args:
        data_dictionary: The dictionary, see build_data_dictionary.

    Returns:
        The Data, or a DataError with the key of the dictionary if it is not valid.
    """
    try:
        return data_adapter.validate_python(data_dictionary)
    except ValidationError as error:
        first_problem = error.errors()[0]["msg"]
        return DataError(
            key=str(data_dictionary.get("key", "")),
            value=first_problem,
            error_type=type(error).__name__,
        )


def build_data_or_report_error(data_info: DataInfo, value: Any) -> Data:
    """
    Builds the Data of a value.

    Args:
        data_info: The key, the units and the dtype, if it is known.
        value: The value that was read.

    Returns:
        The Data, or a DataError with the same key if the value is not valid, so the
        other values of the same read are not lost.
    """
    data_dictionary = build_data_dictionary(data_info, value)
    return validate_data_dictionary_or_report_error(data_dictionary)
