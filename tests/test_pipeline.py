import asyncio
import logging

import pytest
from pydantic import ValidationError

from microbit_projects_tools import main as main_module
from microbit_projects_tools.models.data import Data, DataString
from microbit_projects_tools.pipeline import DataPipeline, DataPipelineConfig
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig
from microbit_projects_tools.transformers.abcs import (
    TransformerAbstract,
    TransformerAbstractConfig,
)


class CountingReader(ReaderAbstract[Data]):
    """Returns the cycle number as data."""

    def __init__(self) -> None:
        super().__init__(ReaderAbstractConfig())
        self.calls = 0

    async def get(self) -> list[Data]:
        self.calls += 1
        return [DataString(key="n", value=str(self.calls))]


class RecordingSender(SenderAbstract):
    """Records the data and the loop time of each call; cancels after stop_after calls."""

    def __init__(self, stop_after: int | None = None) -> None:
        super().__init__(SenderAbstractConfig())
        self.received: list[list[Data]] = []
        self.times: list[float] = []
        self.stop_after = stop_after

    async def send(self, data: list[Data]) -> None:
        self.received.append(data)
        self.times.append(asyncio.get_running_loop().time())
        if self.stop_after is not None and len(self.received) >= self.stop_after:
            raise asyncio.CancelledError


class FailingSender(SenderAbstract):
    def __init__(self) -> None:
        super().__init__(SenderAbstractConfig())

    async def send(self, data: list[Data]) -> None:
        raise ConnectionError("unreachable")


def pipeline(*senders: SenderAbstract, interval_s: float = 0.01) -> DataPipeline:
    return DataPipeline(
        DataPipelineConfig(interval_s=interval_s), CountingReader(), list(senders)
    )


def values(sender: RecordingSender) -> list[list[str | float | int]]:
    return [[item.value for item in cycle] for cycle in sender.received]


def test_run_cycle_sends_data_to_every_sender() -> None:
    first, second = RecordingSender(), RecordingSender()

    asyncio.run(pipeline(first, second).run_cycle())

    assert values(first) == values(second) == [["1"]]


class SuffixTransformer(TransformerAbstract):
    """Appends a suffix to every value, to check the order transformers run in."""

    def __init__(self, suffix: str) -> None:
        super().__init__(TransformerAbstractConfig(key="n"))
        self.suffix = suffix

    async def transform(self, data: list[Data]) -> list[Data]:
        return [DataString(key=d.key, value=f"{d.value}{self.suffix}") for d in data]


def test_transformers_run_in_order_before_senders() -> None:
    recorder = RecordingSender()
    pipe = DataPipeline(
        DataPipelineConfig(interval_s=0.01),
        CountingReader(),
        [recorder],
        transformers=[SuffixTransformer("-a"), SuffixTransformer("-b")],
    )

    asyncio.run(pipe.run_cycle())

    assert values(recorder) == [["1-a-b"]]


def test_without_transformers_data_reaches_senders_unmodified() -> None:
    class FixedReader(ReaderAbstract[Data]):
        def __init__(self, data: list[Data]) -> None:
            super().__init__(ReaderAbstractConfig())
            self.data = data

        async def get(self) -> list[Data]:
            return self.data

    data: list[Data] = [DataString(key="n", value="1")]
    recorder = RecordingSender()
    pipe = DataPipeline(DataPipelineConfig(), FixedReader(data), [recorder], [])

    asyncio.run(pipe.run_cycle())

    assert recorder.received == [data]
    assert recorder.received[0][0] is data[0]


def test_failing_sender_is_logged_and_others_still_receive(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recorder = RecordingSender()

    with caplog.at_level(logging.ERROR):
        asyncio.run(pipeline(FailingSender(), recorder).run_cycle())

    assert values(recorder) == [["1"]]
    assert "Sender FailingSender failed" in caplog.text
    assert "unreachable" in caplog.text


def test_run_loops_until_cancelled() -> None:
    recorder = RecordingSender(stop_after=5)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(pipeline(recorder).run())

    assert values(recorder) == [["1"], ["2"], ["3"], ["4"], ["5"]]


def test_cycles_start_every_interval() -> None:
    recorder = RecordingSender(stop_after=4)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(pipeline(recorder, interval_s=0.05).run())

    gaps = [b - a for a, b in zip(recorder.times, recorder.times[1:], strict=False)]
    assert all(0.04 < gap < 0.08 for gap in gaps), gaps


def test_slow_cycle_logs_warning_and_continues(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class SlowSender(RecordingSender):
        async def send(self, data: list[Data]) -> None:
            await asyncio.sleep(0.03)
            await super().send(data)

    recorder = SlowSender(stop_after=2)

    with caplog.at_level(logging.WARNING), pytest.raises(asyncio.CancelledError):
        asyncio.run(pipeline(recorder, interval_s=0.01).run())

    assert len(recorder.received) == 2
    assert "longer than interval_s" in caplog.text


@pytest.mark.parametrize("interval_s", [0, -1])
def test_interval_must_be_positive(interval_s: float) -> None:
    with pytest.raises(ValidationError):
        DataPipelineConfig(interval_s=interval_s)


def test_main_stops_cleanly_on_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class InterruptedPipeline:
        async def run(self) -> None:
            raise KeyboardInterrupt

    monkeypatch.setattr(main_module, "Settings", lambda: None)
    monkeypatch.setattr(main_module, "build_pipeline", lambda _: InterruptedPipeline())

    main_module.main()

    assert capsys.readouterr().out == "Stopped.\n"
