import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, cast

import httpx
from pydantic import Field, SecretStr

from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.traffic import CountingTransport, TrafficMeter

log = logging.getLogger(__name__)

FIELD_KEY = re.compile(r"field[1-8]")
"""The keys of the data that ThingSpeak stores: a channel has fields 1 to 8."""


def is_field_key(key: str) -> bool:
    """
    Tells whether the key of a Data is the name of a ThingSpeak field, field1 to field8.
    """
    return FIELD_KEY.fullmatch(key) is not None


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


class ThingSpeakSender(SenderAbstract):
    """
    Sender that posts the data of each cycle as one update of a ThingSpeak channel.

    The key of each Data is the ThingSpeak field it goes to (field1 to field8); other
    keys and DataError items are skipped. If nothing is left, nothing is posted.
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
        should_count_bytes = transport is None and meter is not None
        if should_count_bytes:
            self.transport = CountingTransport(cast(TrafficMeter, meter))
        self.on_entry = on_entry
        self.on_report = on_report
        self._api_key = self._resolve_api_key()

    def _resolve_api_key(self) -> SecretStr:
        """
        Returns the write API key from the configuration or the environment.
        """
        is_key_in_configuration = self.config.api_key is not None
        if is_key_in_configuration:
            return cast(SecretStr, self.config.api_key)
        key_from_environment = os.environ.get(self.config.api_key_env)
        is_key_missing = not key_from_environment
        if is_key_missing:
            raise ValueError(
                f"No ThingSpeak write API key for channel {self.config.channel_id}: "
                f"set api_key or the {self.config.api_key_env} environment variable"
            )
        return SecretStr(cast(str, key_from_environment))

    def payload(self, data: list[Data]) -> dict[str, str]:
        """
        Returns the field values of the update, e.g. {"field2": "21.5"}.

        If a key appears more than once in data, the last value is used.
        """
        field_values: dict[str, str] = {}
        for item in data:
            is_error = isinstance(item, DataError)
            is_not_a_field = not is_field_key(item.key)
            should_be_skipped = is_error or is_not_a_field
            if should_be_skipped:
                continue
            field_values[item.key] = str(item.value)
        return field_values

    async def send(
        self,
        data: list[Data],
    ) -> None:
        """
        Posts the data of the fields as one update of the channel.

        Args:
            data: The data of the cycle.

        Raises:
            httpx.HTTPError: If the request fails or returns an error status.
            ThingSpeakError: If ThingSpeak answers 0, i.e. it did not store the update;
                it does so, for example, when updates come faster than the channel
                allows (15 s on a free account).
        """
        fields = self.payload(data)
        has_nothing_to_send = not fields
        if has_nothing_to_send:
            log.debug("Channel %s: no data of a field to send", self.config.channel_id)
            return

        response = await self._post_update(fields)
        entry = response.text.strip()
        is_update_rejected = entry in ("", "0")
        if is_update_rejected:
            raise ThingSpeakError(
                f"Channel {self.config.channel_id} rejected the update {fields}"
            )
        log.info("Channel %s: entry %s %s", self.config.channel_id, entry, fields)
        self._tell_listeners_about_stored_update(entry, fields, response)

    async def _post_update(self, fields: dict[str, str]) -> httpx.Response:
        """
        Posts the fields to ThingSpeak and returns its answer.

        A new client is used per update: each one opens its own connection, as the
        micro:bit with a modem will, so the handshake is part of the cost of every
        message.

        Args:
            fields: The values by field, e.g. {"field2": "21.5"}.

        Raises:
            httpx.HTTPError: If the request fails or returns an error status.
        """
        async with httpx.AsyncClient(
            transport=self.transport, timeout=self.config.timeout_s
        ) as client:
            response = await client.post(
                self.config.url,
                data={"api_key": self._api_key.get_secret_value(), **fields},
            )
        response.raise_for_status()
        return response

    def _tell_listeners_about_stored_update(
        self, entry: str, fields: dict[str, str], response: httpx.Response
    ) -> None:
        """
        Calls on_entry and on_report, if they were given, for an update that
        ThingSpeak stored.

        Args:
            entry: The entry number ThingSpeak gave the update.
            fields: The values sent, by field.
            response: The answer of ThingSpeak.
        """
        has_entry_listener = self.on_entry is not None
        has_report_listener = self.on_report is not None
        if has_entry_listener:
            cast(Callable[[str, dict[str, str]], None], self.on_entry)(entry, fields)
        if has_report_listener:
            cast(Callable[[SendReport], None], self.on_report)(
                SendReport(
                    entry=entry,
                    fields=fields,
                    status_code=response.status_code,
                    scheme=response.url.scheme,
                )
            )
