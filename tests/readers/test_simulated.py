import asyncio
import itertools
import statistics
from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from microbit_projects_tools.models.data import DataFloat
from microbit_projects_tools.readers.sequence import ReaderConfig
from microbit_projects_tools.readers.simulated import (
    SimulatedHumidityReaderConfig,
    SimulatedPressureReaderConfig,
    SimulatedReader,
    SimulatedReaderConfig,
    SimulatedTemperatureReaderConfig,
)

# 2026-06-21 00:00:00 UTC
MIDNIGHT = datetime(2026, 6, 21, tzinfo=UTC).timestamp()
HOUR = 3600.0


class FakeClock:
    def __init__(self, start: float = MIDNIGHT) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def read(reader: SimulatedReader) -> float:
    (data,) = asyncio.run(reader.get())
    assert isinstance(data, DataFloat)
    return data.value


def series(
    config: SimulatedReaderConfig, step_s: float, count: int, start: float = MIDNIGHT
) -> list[float]:
    clock = FakeClock(start)
    reader = SimulatedReader(config, clock=clock)
    values = []
    for _ in range(count):
        values.append(read(reader))
        clock.now += step_s
    return values


ALL_CONFIGS = [
    SimulatedTemperatureReaderConfig(seed=1),
    SimulatedPressureReaderConfig(seed=1),
    SimulatedHumidityReaderConfig(seed=1),
]


@pytest.mark.parametrize("config", ALL_CONFIGS, ids=lambda c: c.reader_type)
def test_defaults_produce_data_with_key_and_unit(config: SimulatedReaderConfig) -> None:
    (data,) = asyncio.run(SimulatedReader(config, clock=FakeClock()).get())

    assert isinstance(data, DataFloat)
    assert (data.key, data.units) == (
        config.data_config.key,
        config.data_config.units,
    )


@pytest.mark.parametrize("config", ALL_CONFIGS, ids=lambda c: c.reader_type)
def test_values_stay_realistic_over_a_month(config: SimulatedReaderConfig) -> None:
    values = series(config, step_s=HOUR, count=24 * 30)

    assert all(config.minimum <= v <= config.maximum for v in values)
    assert abs(statistics.mean(values) - config.mean) < 3 * config.daily_amplitude + 5


@pytest.mark.parametrize("config", ALL_CONFIGS, ids=lambda c: c.reader_type)
def test_values_evolve_along_time(config: SimulatedReaderConfig) -> None:
    values = series(config, step_s=HOUR, count=48)

    # Pressure moves slowly and is rounded to 0.1 hPa, so some hours repeat a value.
    assert len(set(values)) > 24


def test_consecutive_readings_change_gradually() -> None:
    values = series(SimulatedTemperatureReaderConfig(seed=3), step_s=16, count=200)

    steps = [abs(b - a) for a, b in itertools.pairwise(values)]
    assert max(steps) < 0.5


def test_daily_cycle_peaks_at_peak_hour_without_randomness() -> None:
    config = SimulatedTemperatureReaderConfig(volatility=0, seed=1)
    values = series(config, step_s=HOUR, count=24)

    assert values.index(max(values)) == 15
    assert values.index(min(values)) == 3
    assert max(values) == pytest.approx(config.mean + config.daily_amplitude)
    assert min(values) == pytest.approx(config.mean - config.daily_amplitude)


def test_humidity_peaks_at_dawn() -> None:
    values = series(SimulatedHumidityReaderConfig(volatility=0), step_s=HOUR, count=24)

    assert values.index(max(values)) == 5


def test_utc_offset_moves_the_cycle() -> None:
    config = SimulatedTemperatureReaderConfig(volatility=0, utc_offset_h=2)
    values = series(config, step_s=HOUR, count=24)

    assert values.index(max(values)) == 13


def test_time_scale_speeds_up_the_cycle() -> None:
    config = SimulatedTemperatureReaderConfig(volatility=0, time_scale=60)
    values = series(config, step_s=60, count=24)

    assert values.index(max(values)) == 15


def test_same_seed_gives_same_values() -> None:
    def make() -> list[float]:
        return series(SimulatedPressureReaderConfig(seed=42), step_s=HOUR, count=10)

    assert make() == make()


def test_values_are_clamped() -> None:
    config = SimulatedTemperatureReaderConfig(mean=100, maximum=45, seed=1)

    assert series(config, step_s=HOUR, count=5) == [45.0] * 5


def test_values_are_rounded() -> None:
    values = series(SimulatedPressureReaderConfig(seed=1), step_s=HOUR, count=5)

    assert all(v == round(v, 1) for v in values)


def test_parsed_from_reader_config_union() -> None:
    adapter = TypeAdapter(ReaderConfig)

    assert isinstance(
        adapter.validate_python({"reader_type": "simulated_temperature"}),
        SimulatedTemperatureReaderConfig,
    )
    assert isinstance(
        adapter.validate_python({"reader_type": "simulated_pressure", "mean": 1000}),
        SimulatedPressureReaderConfig,
    )
    assert isinstance(
        adapter.validate_python({"reader_type": "simulated_humidity"}),
        SimulatedHumidityReaderConfig,
    )


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"minimum": 10, "maximum": 10}, id="minimum not below maximum"),
        pytest.param({"peak_hour": 24}, id="peak_hour 24"),
        pytest.param({"reversion": 0}, id="reversion 0"),
        pytest.param({"time_scale": 0}, id="time_scale 0"),
        pytest.param({"dtype": "integer"}, id="dtype not float"),
        pytest.param({"volatility": -1}, id="negative volatility"),
        pytest.param({"daily_amplitude": -1}, id="negative amplitude"),
        pytest.param({"decimals": -1}, id="negative decimals"),
    ],
)
def test_invalid_config_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SimulatedTemperatureReaderConfig.model_validate(overrides)


def test_data_config_replaces_the_whole_default() -> None:
    config = SimulatedTemperatureReaderConfig.model_validate(
        {"data_config": {"key": "field2"}}
    )

    assert (config.data_config.key, config.data_config.units) == ("field2", None)


def test_data_config_refuses_a_dtype_that_is_not_float() -> None:
    with pytest.raises(ValidationError):
        SimulatedTemperatureReaderConfig.model_validate(
            {"data_config": {"key": "field2", "dtype": "integer"}}
        )
