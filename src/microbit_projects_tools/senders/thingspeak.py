import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal

import httpx
from pydantic import Field, SecretStr, field_validator

from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.traffic import CountingTransport, TrafficMeter

log = logging.getLogger(__name__)

FieldNumber = Annotated[int, Field(ge=1, le=8)]


@dataclass(frozen=True)
class SendReport:
    """
    What ThingSpeak answered to an update that it stored.
    """

    entry: str
    """The entry number ThingSpeak gave the update."""
    fields: dict[str, str]
    """The fields sent, e.g. {"field2": "21.0"}."""
    status_code: int
    """The HTTP status of the answer."""
    scheme: str
    """"https" or "http", from the URL of the update."""


class ThingSpeakError(Exception):
    """
    Raised when ThingSpeak does not store an update.
    """


class ThingSpeakSenderConfig(SenderAbstractConfig):
    """
    Configuration class for the ThingSpeakSender.

    The write API key is taken from api_key if set, otherwise from the environment
    variable named by api_key_env, so it does not have to be written in the YAML file.
    """

    sender_type: Literal["thingspeak"] = "thingspeak"
    channel_id: int | None = Field(
        None, description="ThingSpeak channel id, used only in the logs."
    )
    fields: dict[FieldNumber, str] = Field(
        ...,
        min_length=1,
        description="Maps each ThingSpeak field number (1-8) to the key of the data "
        "sent in it.",
    )
    api_key: SecretStr | None = Field(
        None,
        description="Write API key of the channel; overrides api_key_env.",
    )
    api_key_env: str = Field(
        "THINGSPEAK_API_KEY",
        description="Environment variable holding the write API key.",
    )
    url: str = Field(
        "https://api.thingspeak.com/update",
        description="ThingSpeak update endpoint.",
    )
    timeout_s: float = Field(10.0, gt=0, description="Timeout of each request.")
    required_any_of: list[str] = Field(
        default_factory=list,
        description="If not empty, an update is posted only if the data has at least "
        "one of these keys; e.g. so that a timestamp alone is not posted.",
    )

    @field_validator("fields")
    @classmethod
    def _keys_are_unique(cls, fields: dict[int, str]) -> dict[int, str]:
        """
        Refuses a data key mapped to more than one field.
        """
        keys = list(fields.values())
        duplicates = sorted({key for key in keys if keys.count(key) > 1})
        if duplicates:
            raise ValueError(f"keys mapped to more than one field: {duplicates}")
        return fields


class ThingSpeakSender(SenderAbstract):
    """
    Sender that posts the data of each cycle as one update of a ThingSpeak channel.

    Only the data whose key is mapped in config.fields is sent; DataError items are
    skipped. If no mapped data is left, or none of config.required_any_of, nothing is
    posted.
    """

    def __init__(
        self,
        config: ThingSpeakSenderConfig,
        transport: httpx.AsyncBaseTransport | None = None,
        on_entry: Callable[[str, dict[str, str]], None] | None = None,
        on_report: Callable[[SendReport], None] | None = None,
        meter: TrafficMeter | None = None,
    ):
        """
        Initializes the ThingSpeakSender with the given configuration.

        Args:
            config: The configuration for the ThingSpeakSender.
            transport: HTTP transport for the requests; the default sends them to the
                network. Tests pass an httpx.MockTransport.
            on_entry: Called after each stored update with the entry number ThingSpeak
                gave it and the fields sent, e.g. to tell the user.
            on_report: Called after each stored update with the answer of ThingSpeak,
                including the HTTP status.
            meter: If given, and no transport is, the bytes of the requests are
                counted in it, TLS handshake included.

        Raises:
            ValueError: If there is no write API key.
        """
        super().__init__(config)
        self.config: ThingSpeakSenderConfig = config
        self.transport = transport
        if transport is None and meter is not None:
            self.transport = CountingTransport(meter)
        self.on_entry = on_entry
        self.on_report = on_report
        self._api_key = self._resolve_api_key()
        self._field_by_key = {key: number for number, key in config.fields.items()}

    def _resolve_api_key(self) -> SecretStr:
        """
        Returns the write API key from the configuration or the environment.
        """
        if self.config.api_key is not None:
            return self.config.api_key
        value = os.environ.get(self.config.api_key_env)
        if not value:
            raise ValueError(
                f"No ThingSpeak write API key for channel {self.config.channel_id}: "
                f"set api_key or the {self.config.api_key_env} environment variable"
            )
        return SecretStr(value)

    def payload(self, data: list[Data]) -> dict[str, str]:
        """
        Returns the field values of the update, e.g. {"field1": "21.5"}.

        If a key appears more than once in data, the last value is used.
        """
        values: dict[str, str] = {}
        for item in data:
            number = self._field_by_key.get(item.key)
            if number is None or isinstance(item, DataError):
                continue
            values[f"field{number}"] = str(item.value)
        return values

    async def send(
        self,
        data: list[Data],
    ) -> None:
        """
        Posts the mapped data as one update of the channel.

        Args:
            data: The data of the cycle.

        Raises:
            httpx.HTTPError: If the request fails or returns an error status.
            ThingSpeakError: If ThingSpeak answers 0, i.e. it did not store the update;
                it does so, for example, when updates come faster than the channel
                allows (15 s on a free account).
        """
        fields = self.payload(data)
        if not fields:
            log.debug("Channel %s: no mapped data to send", self.config.channel_id)
            return
        if not self._has_required_data(data):
            log.debug("Channel %s: none of the required data", self.config.channel_id)
            return

        # A new client per update: each one opens its own connection, as the micro:bit
        # with a modem will, so the handshake is part of the cost of every message.
        async with httpx.AsyncClient(
            transport=self.transport, timeout=self.config.timeout_s
        ) as client:
            response = await client.post(
                self.config.url,
                data={"api_key": self._api_key.get_secret_value(), **fields},
            )
        response.raise_for_status()

        entry = response.text.strip()
        if entry in ("", "0"):
            raise ThingSpeakError(
                f"Channel {self.config.channel_id} rejected the update {fields}"
            )
        log.info("Channel %s: entry %s %s", self.config.channel_id, entry, fields)
        if self.on_entry is not None:
            self.on_entry(entry, fields)
        if self.on_report is not None:
            self.on_report(
                SendReport(
                    entry=entry,
                    fields=fields,
                    status_code=response.status_code,
                    scheme=response.url.scheme,
                )
            )

    def _has_required_data(self, data: list[Data]) -> bool:
        """
        Tells whether data has at least one valid item of config.required_any_of.
        """
        if not self.config.required_any_of:
            return True
        return any(
            item.key in self.config.required_any_of and not isinstance(item, DataError)
            for item in data
        )
