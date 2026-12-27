from typing import Any

from microbit_projects_tools.pipeline import DataPipeline
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig
from microbit_projects_tools.readers.line_readers.line_file_readers.file.comma_separated_text_file import (
    CommaSeparatedTextFileReader,
    CommaSeparatedTextFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.json_file import (
    JsonFileReader,
    JsonFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.single_value_text_file import (
    SingleValueTextFileReader,
    SingleValueTextFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.comma_separated_log_file import (
    CommaSeparatedLogFileReader,
    CommaSeparatedLogFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.json_log import (
    JsonLogReader,
    JsonLogReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.single_value_log_file import (
    SingleValueLogFileReader,
    SingleValueLogFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.serial_port import (
    SerialPortReader,
    SerialPortReaderConfig,
)
from microbit_projects_tools.readers.sequence import (
    SequenceReader,
    SequenceReaderConfig,
)
from microbit_projects_tools.readers.simulated import (
    SimulatedHumidityReaderConfig,
    SimulatedPressureReaderConfig,
    SimulatedReader,
    SimulatedTemperatureReaderConfig,
)
from microbit_projects_tools.readers.timestamp import (
    TimestampReader,
    TimestampReaderConfig,
)
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.senders.screen import ScreenSender, ScreenSenderConfig
from microbit_projects_tools.senders.thingspeak import (
    ThingSpeakSender,
    ThingSpeakSenderConfig,
)
from microbit_projects_tools.settings import Settings
from microbit_projects_tools.transformers.abcs import (
    TransformerAbstract,
    TransformerAbstractConfig,
)
from microbit_projects_tools.transformers.identity import (
    IdentityTransformer,
    IdentityTransformerConfig,
)

READERS: dict[type[ReaderAbstractConfig], type[ReaderAbstract]] = {
    SingleValueTextFileReaderConfig: SingleValueTextFileReader,
    SingleValueLogFileReaderConfig: SingleValueLogFileReader,
    CommaSeparatedTextFileReaderConfig: CommaSeparatedTextFileReader,
    CommaSeparatedLogFileReaderConfig: CommaSeparatedLogFileReader,
    JsonFileReaderConfig: JsonFileReader,
    JsonLogReaderConfig: JsonLogReader,
    SerialPortReaderConfig: SerialPortReader,
    TimestampReaderConfig: TimestampReader,
    SimulatedTemperatureReaderConfig: SimulatedReader,
    SimulatedPressureReaderConfig: SimulatedReader,
    SimulatedHumidityReaderConfig: SimulatedReader,
    SequenceReaderConfig: SequenceReader,
}
"""Maps each reader configuration class to the reader class it builds."""

SENDERS: dict[type[SenderAbstractConfig], type[SenderAbstract]] = {
    ScreenSenderConfig: ScreenSender,
    ThingSpeakSenderConfig: ThingSpeakSender,
}
"""Maps each sender configuration class to the sender class it builds."""

TRANSFORMERS: dict[type[TransformerAbstractConfig], type[TransformerAbstract]] = {
    IdentityTransformerConfig: IdentityTransformer,
}
"""Maps each transformer configuration class to the transformer class it builds."""

BuildableConfig = (
    ReaderAbstractConfig | SenderAbstractConfig | TransformerAbstractConfig
)
Buildable = ReaderAbstract | SenderAbstract | TransformerAbstract


def build(config: BuildableConfig) -> Buildable:
    """
    Builds the object that matches the given configuration, downstream objects first.

    Every field of the configuration whose value is a buildable configuration, or
    a list of them, is built first (recursively) and passed to the constructor as a
    keyword argument with the field's name. For example, SequenceReaderConfig.readers
    becomes SequenceReader(config, readers=[...]).

    The lookup uses the exact class of the configuration, so a subclass of a registered
    configuration class must be registered itself.

    Args:
        config: The configuration of the object to build.

    Returns:
        The object, initialized with the configuration and its downstream objects.

    Raises:
        ValueError: If nothing is registered for a configuration class.
    """
    registry: dict[type[Any], type[Any]] = {**READERS, **SENDERS, **TRANSFORMERS}
    try:
        built_class = registry[type(config)]
    except KeyError:
        raise ValueError(f"Nothing registered for {type(config).__name__}") from None

    dependencies = build_dependencies_of_configuration(config)
    built: Buildable = built_class(config, **dependencies)
    return built


def build_dependencies_of_configuration(config: BuildableConfig) -> dict[str, Any]:
    """
    Builds the objects of the fields of a configuration that are themselves
    buildable configurations, or lists of them.

    Args:
        config: The configuration whose fields are inspected.

    Returns:
        The built objects by the name of the field they come from.
    """
    dependencies: dict[str, Any] = {}
    for field_name in type(config).model_fields:
        field_value = getattr(config, field_name)
        is_buildable_configuration = isinstance(field_value, BuildableConfig)
        is_list_of_buildable_configurations = isinstance(field_value, list) and any(
            isinstance(item, BuildableConfig) for item in field_value
        )
        if is_buildable_configuration:
            dependencies[field_name] = build(field_value)
        elif is_list_of_buildable_configurations:
            dependencies[field_name] = [build(item) for item in field_value]
    return dependencies


def build_reader(config: ReaderAbstractConfig) -> ReaderAbstract:
    """
    Builds the reader that matches the given configuration; see build().
    """
    reader = build(config)
    assert isinstance(reader, ReaderAbstract)
    return reader


def build_sender(config: SenderAbstractConfig) -> SenderAbstract:
    """
    Builds the sender that matches the given configuration; see build().
    """
    sender = build(config)
    assert isinstance(sender, SenderAbstract)
    return sender


def build_transformer(config: TransformerAbstractConfig) -> TransformerAbstract:
    """
    Builds the transformer that matches the given configuration; see build().
    """
    transformer = build(config)
    assert isinstance(transformer, TransformerAbstract)
    return transformer


def build_from_settings(settings: Settings) -> SequenceReader:
    """
    Builds the top-level SequenceReader from the readers in the settings.

    Args:
        settings: The application settings.

    Returns:
        A SequenceReader over every reader in settings.readers.
    """
    reader = build_reader(SequenceReaderConfig(readers=settings.readers))
    assert isinstance(reader, SequenceReader)
    return reader


def build_senders(settings: Settings) -> list[SenderAbstract]:
    """
    Builds every sender in the settings, in order.

    Args:
        settings: The application settings.

    Returns:
        One sender per item of settings.senders.
    """
    return [build_sender(config) for config in settings.senders]


def build_transformers(settings: Settings) -> list[TransformerAbstract]:
    """
    Builds every transformer in the settings, in order.

    Args:
        settings: The application settings.

    Returns:
        One transformer per item of settings.transformers.
    """
    return [build_transformer(config) for config in settings.transformers]


def build_pipeline(settings: Settings) -> DataPipeline:
    """
    Builds the DataPipeline with every reader, transformer and sender in the settings.

    Args:
        settings: The application settings.

    Returns:
        The pipeline, ready to run.
    """
    return DataPipeline(
        config=settings.pipeline,
        reader=build_from_settings(settings),
        senders=build_senders(settings),
        transformers=build_transformers(settings),
    )
