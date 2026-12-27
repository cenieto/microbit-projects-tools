"""
Application settings.

Values come from these sources, highest priority first:

1. Arguments passed to Settings(...).
2. Environment variables prefixed with MICROBIT_TOOLS_, e.g. MICROBIT_TOOLS_READERS='[{...}]' (JSON).
3. The YAML file named by the MICROBIT_TOOLS_SETTINGS_FILE environment variable
   (default: config.yaml in the working directory). A missing file is skipped.

YAML example:

    readers:
      - reader_type: single_value_text_file
        data_config: {key: temperature, dtype: float, units: C}
        file_path: data/temperature.txt
      - reader_type: sequence
        readers:
          - {reader_type: single_value_text_file, data_config: {key: pressure, dtype: float}, file_path: p.txt}

    transformers:
      - transformer_type: identity
        key: temperature

    senders:
      - sender_type: screen

    pipeline:
      interval_s: 1.0
"""

import os
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from microbit_projects_tools.pipeline import DataPipelineConfig
from microbit_projects_tools.readers.sequence import ReaderConfig
from microbit_projects_tools.senders.screen import ScreenSenderConfig
from microbit_projects_tools.senders.thingspeak import ThingSpeakSenderConfig
from microbit_projects_tools.transformers.identity import IdentityTransformerConfig

SETTINGS_FILE_ENV = "MICROBIT_TOOLS_SETTINGS_FILE"
DEFAULT_SETTINGS_FILE = Path("config.yaml")

# Every sender configuration class goes in this union; sender_type picks the class.
SenderConfig = Annotated[
    ScreenSenderConfig | ThingSpeakSenderConfig, Field(discriminator="sender_type")
]

# Every transformer configuration class goes in this union; transformer_type picks the class.
TransformerConfig = Annotated[
    IdentityTransformerConfig, Field(discriminator="transformer_type")
]


def settings_file() -> Path:
    """
    Returns the path of the YAML settings file, from MICROBIT_TOOLS_SETTINGS_FILE or the default.
    """
    return Path(os.environ.get(SETTINGS_FILE_ENV, DEFAULT_SETTINGS_FILE))


class Settings(BaseSettings):
    """
    All the configuration of the application.
    """

    model_config = SettingsConfigDict(
        env_prefix="MICROBIT_TOOLS_",
        extra="forbid",
        frozen=True,
    )

    readers: list[ReaderConfig] = Field(
        ...,
        description="Configuration of each reader, in the order they are read.",
    )
    transformers: list[TransformerConfig] = Field(
        default_factory=list,
        description="Transformers applied to the data of each cycle, in order; "
        "empty or missing means the data is sent unmodified.",
    )
    senders: list[SenderConfig] = Field(
        ...,
        min_length=1,
        description="Configuration of each sender; every one receives all the data.",
    )
    pipeline: DataPipelineConfig = Field(
        default_factory=DataPipelineConfig,
        description="Configuration of the loop that reads and sends the data.",
    )

    @field_validator("transformers", mode="before")
    @classmethod
    def _empty_transformers(cls, value: Any) -> Any:
        """
        Treats an empty value (``transformers:`` with nothing under it) as no transformers.
        """
        is_value_missing = value is None
        return [] if is_value_missing else value

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """
        Uses init arguments, then environment variables, then the YAML file.

        The YAML path is read here, on every instantiation, so MICROBIT_TOOLS_SETTINGS_FILE
        can change between calls.
        """
        return (
            init_settings,
            env_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=settings_file()),
        )
