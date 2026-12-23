import asyncio
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInteger,
    DataString,
)
from microbit_projects_tools.senders.thingspeak import (
    SendReport,
    ThingSpeakError,
    ThingSpeakSender,
    ThingSpeakSenderConfig,
)

FIELDS = {1: "temperature", 2: "pressure", 3: "humidity"}


class FakeThingSpeak:
    """Records the requests and answers with a fixed status and body."""

    def __init__(self, status: int = 200, body: str = "42") -> None:
        self.status = status
        self.body = body
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, text=self.body)

    def form(self, index: int = 0) -> dict[str, str]:
        parsed = parse_qs(self.requests[index].content.decode())
        return {name: values[0] for name, values in parsed.items()}


def make_sender(server: FakeThingSpeak, **config: object) -> ThingSpeakSender:
    settings = {"channel_id": 1, "fields": FIELDS, "api_key": "WRITEKEY", **config}
    return ThingSpeakSender(
        ThingSpeakSenderConfig.model_validate(settings),
        transport=httpx.MockTransport(server),
    )


def cycle() -> list[Data]:
    return [
        DataFloat(key="temperature", value=21.5, unit="C"),
        DataFloat(key="pressure", value=1013.2),
        DataInteger(key="humidity", value=55),
        DataString(key="letter", value="a"),
    ]


def test_posts_mapped_fields_with_api_key() -> None:
    server = FakeThingSpeak()

    asyncio.run(make_sender(server).send(cycle()))

    (request,) = server.requests
    assert request.method == "POST"
    assert str(request.url) == "https://api.thingspeak.com/update"
    assert server.form() == {
        "api_key": "WRITEKEY",
        "field1": "21.5",
        "field2": "1013.2",
        "field3": "55",
    }


def test_data_error_and_unmapped_keys_are_skipped() -> None:
    server = FakeThingSpeak()
    data: list[Data] = [
        DataError.from_exception("temperature", EOFError("empty")),
        DataFloat(key="pressure", value=1013.2),
        DataString(key="letter", value="a"),
    ]

    asyncio.run(make_sender(server).send(data))

    assert server.form() == {"api_key": "WRITEKEY", "field2": "1013.2"}


def test_nothing_is_posted_without_mapped_data() -> None:
    server = FakeThingSpeak()

    asyncio.run(make_sender(server).send([DataString(key="letter", value="a")]))

    assert server.requests == []


def test_rejected_update_raises() -> None:
    server = FakeThingSpeak(body="0")

    with pytest.raises(ThingSpeakError, match="rejected"):
        asyncio.run(make_sender(server).send(cycle()))


def test_http_error_raises() -> None:
    server = FakeThingSpeak(status=500, body="error")

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(make_sender(server).send(cycle()))


def test_api_key_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MY_KEY", "ENVKEY")
    server = FakeThingSpeak()

    sender = make_sender(server, api_key=None, api_key_env="MY_KEY")
    asyncio.run(sender.send(cycle()))

    assert server.form()["api_key"] == "ENVKEY"


def test_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("THINGSPEAK_API_KEY", raising=False)

    with pytest.raises(ValueError, match="THINGSPEAK_API_KEY"):
        make_sender(FakeThingSpeak(), api_key=None)


def test_api_key_is_hidden_in_config() -> None:
    config = ThingSpeakSenderConfig(channel_id=1, fields=FIELDS, api_key="WRITEKEY")  # type: ignore[arg-type]

    assert "WRITEKEY" not in repr(config)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({}, id="empty"),
        pytest.param({0: "t"}, id="field 0"),
        pytest.param({9: "t"}, id="field 9"),
        pytest.param({1: "t", 2: "t"}, id="key in two fields"),
    ],
)
def test_invalid_fields_rejected(fields: dict[int, str]) -> None:
    with pytest.raises(ValidationError):
        ThingSpeakSenderConfig(channel_id=1, fields=fields)


def test_timestamp_is_sent_in_its_field() -> None:
    server = FakeThingSpeak()
    sender = make_sender(server, fields={1: "temperature", 4: "timestamp"})
    data: list[Data] = [
        DataFloat(key="temperature", value=21.5),
        DataString(key="timestamp", value="2026-12-20T13:05:02+00:00"),
    ]

    asyncio.run(sender.send(data))

    assert server.form() == {
        "api_key": "WRITEKEY",
        "field1": "21.5",
        "field4": "2026-12-20T13:05:02+00:00",
    }


def test_nothing_is_posted_without_required_data() -> None:
    server = FakeThingSpeak()
    sender = make_sender(server, required_any_of=["pressure", "humidity"])
    data: list[Data] = [
        DataFloat(key="temperature", value=21.5),
        DataError.from_exception("pressure", EOFError("empty")),
    ]

    asyncio.run(sender.send(data))

    assert server.requests == []


def test_posted_with_one_of_the_required_data() -> None:
    server = FakeThingSpeak()
    sender = make_sender(server, required_any_of=["pressure", "humidity"])

    asyncio.run(sender.send([DataFloat(key="pressure", value=1013.2)]))

    assert server.form() == {"api_key": "WRITEKEY", "field2": "1013.2"}


def test_on_entry_is_called_after_a_stored_update() -> None:
    entries: list[tuple[str, dict[str, str]]] = []
    sender = ThingSpeakSender(
        ThingSpeakSenderConfig.model_validate(
            {"channel_id": 1, "fields": FIELDS, "api_key": "WRITEKEY"}
        ),
        transport=httpx.MockTransport(FakeThingSpeak(body="42")),
        on_entry=lambda entry, fields: entries.append((entry, fields)),
    )

    asyncio.run(sender.send([DataFloat(key="pressure", value=1013.2)]))

    assert entries == [("42", {"field2": "1013.2"})]


def test_send_calls_on_report_with_the_status_and_the_scheme() -> None:
    reports: list[SendReport] = []
    server = FakeThingSpeak()
    sender = ThingSpeakSender(
        ThingSpeakSenderConfig.model_validate(
            {"channel_id": 1, "fields": FIELDS, "api_key": "WRITEKEY"}
        ),
        transport=httpx.MockTransport(server),
        on_report=reports.append,
    )

    asyncio.run(sender.send(cycle()))

    assert [
        (report.entry, report.status_code, report.scheme) for report in reports
    ] == [("42", 200, "https")]


def test_send_does_not_call_on_report_when_thingspeak_stores_nothing() -> None:
    reports: list[SendReport] = []
    sender = ThingSpeakSender(
        ThingSpeakSenderConfig.model_validate(
            {"channel_id": 1, "fields": FIELDS, "api_key": "WRITEKEY"}
        ),
        transport=httpx.MockTransport(FakeThingSpeak(body="0")),
        on_report=reports.append,
    )

    with pytest.raises(ThingSpeakError):
        asyncio.run(sender.send(cycle()))

    assert reports == []
