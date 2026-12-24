import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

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
    value: float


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


Data = Annotated[
    DataString | DataFloat | DataInteger | DataError,
    Field(discriminator="dtype"),
]
data_adapter = TypeAdapter(Data)
