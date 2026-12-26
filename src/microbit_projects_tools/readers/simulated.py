"""
Readers that simulate weather measurements, to test the pipeline without sensors.

Each value is a daily cycle plus a slowly varying random deviation, clamped to physical
limits:

    value(t) = mean + daily_amplitude * cos(2 * pi * (hour(t) - peak_hour) / 24) + drift(t)

drift(t) is a mean-reverting random walk (Ornstein-Uhlenbeck process): it moves randomly
by about `volatility` per square root of hour and is pulled back to 0 at rate
`reversion` per hour, so it varies like the weather but never wanders off. It is updated
from the time elapsed between reads, so the evolution does not depend on interval_s.
"""

import math
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from microbit_projects_tools.models.data import (
    Data,
    DataInfo,
    build_data_or_report_error,
)
from microbit_projects_tools.readers.abcs import (
    ReaderAbstract,
    ReaderAbstractConfig,
)

# The rules live in the types so that subclasses, which redefine the fields to change
# their defaults, keep them: a redefined field does not inherit its Field(...) rules.
Amplitude = Annotated[
    float, Field(ge=0, description="Half the difference between the daily max and min.")
]
Hour = Annotated[
    float,
    Field(ge=0, lt=24, description="Hour of the day (local time) of the daily max."),
]
Volatility = Annotated[
    float,
    Field(ge=0, description="Size of the random variation, per square root of hour."),
]
Reversion = Annotated[
    float,
    Field(gt=0, description="Rate, per hour, at which the random variation fades."),
]
Decimals = Annotated[int, Field(ge=0, description="Decimals of the returned value.")]


class SimulatedDataInfo(DataInfo):
    """
    The DataInfo of a simulated measurement, which is always a float.
    """

    dtype: Literal["float"] = "float"


class SimulatedTemperatureDataInfo(SimulatedDataInfo):
    """
    The default DataInfo of the simulated temperature.
    """

    key: str = "temperature"
    units: str | None = "C"


class SimulatedPressureDataInfo(SimulatedDataInfo):
    """
    The default DataInfo of the simulated pressure.
    """

    key: str = "pressure"
    units: str | None = "hPa"


class SimulatedHumidityDataInfo(SimulatedDataInfo):
    """
    The default DataInfo of the simulated humidity.
    """

    key: str = "humidity_relative"
    units: str | None = "%"


class SimulatedReaderConfig(ReaderAbstractConfig):
    """
    Base configuration of the simulated readers; subclasses set realistic defaults.
    """

    data_config: SimulatedDataInfo = Field(
        ..., description="The key, the dtype and the units of the Data."
    )
    mean: float = Field(..., description="Average value over a day.")
    daily_amplitude: Amplitude
    peak_hour: Hour
    volatility: Volatility
    reversion: Reversion
    minimum: float = Field(..., description="Lowest value returned.")
    maximum: float = Field(..., description="Highest value returned.")
    decimals: Decimals
    utc_offset_h: float = Field(
        0.0, ge=-14, le=14, description="Offset of the local time from UTC, in hours."
    )
    time_scale: float = Field(
        1.0,
        gt=0,
        description="Simulated hours per real hour; e.g. 360 shows a day in 4 minutes.",
    )
    seed: int | None = Field(None, description="Seed for reproducible values.")

    @model_validator(mode="after")
    def _minimum_below_maximum(self) -> Self:
        """
        Refuses limits that leave no room for a value.
        """
        is_range_empty = self.minimum >= self.maximum
        if is_range_empty:
            raise ValueError("minimum must be lower than maximum")
        return self


class SimulatedTemperatureReaderConfig(SimulatedReaderConfig):
    """
    Simulated air temperature in °C: warmest mid-afternoon, coldest before dawn.
    """

    reader_type: Literal["simulated_temperature"] = "simulated_temperature"
    data_config: SimulatedTemperatureDataInfo = Field(
        default_factory=SimulatedTemperatureDataInfo
    )
    mean: float = 18.0
    daily_amplitude: Amplitude = 6.0
    peak_hour: Hour = 15.0
    volatility: Volatility = 1.0
    reversion: Reversion = 0.3
    minimum: float = -30.0
    maximum: float = 50.0
    decimals: Decimals = 2


class SimulatedPressureReaderConfig(SimulatedReaderConfig):
    """
    Simulated sea-level pressure in hPa: small daily change, slow weather systems.
    """

    reader_type: Literal["simulated_pressure"] = "simulated_pressure"
    data_config: SimulatedPressureDataInfo = Field(
        default_factory=SimulatedPressureDataInfo
    )
    mean: float = 1013.25
    daily_amplitude: Amplitude = 0.8
    peak_hour: Hour = 10.0
    volatility: Volatility = 1.5
    reversion: Reversion = 0.03
    minimum: float = 950.0
    maximum: float = 1060.0
    decimals: Decimals = 1


class SimulatedHumidityReaderConfig(SimulatedReaderConfig):
    """
    Simulated relative humidity in %: highest at dawn, lowest mid-afternoon.
    """

    reader_type: Literal["simulated_humidity"] = "simulated_humidity"
    data_config: SimulatedHumidityDataInfo = Field(
        default_factory=SimulatedHumidityDataInfo
    )
    mean: float = 65.0
    daily_amplitude: Amplitude = 15.0
    peak_hour: Hour = 5.0
    volatility: Volatility = 4.0
    reversion: Reversion = 0.3
    minimum: float = 5.0
    maximum: float = 100.0
    decimals: Decimals = 1


class SimulatedReader(ReaderAbstract):
    """
    Data reader that returns a simulated measurement; see the module docstring.
    """

    def __init__(
        self,
        config: SimulatedReaderConfig,
        clock: Callable[[], float] = time.time,
    ):
        """
        Initializes the SimulatedReader with the given configuration.

        Args:
            config: The configuration for the SimulatedReader.
            clock: Returns the current time in seconds since the epoch; tests pass a
                fake one.
        """
        super().__init__(config)
        self.config: SimulatedReaderConfig = config
        self._clock = clock
        self._rng = random.Random(config.seed)
        self._start = clock()
        self._last_read = self._start
        # Start the variation at a typical value instead of always at 0.
        self._drift = self._rng.gauss(0, self._stationary_deviation())

    def _stationary_deviation(self) -> float:
        """
        Returns the typical size of the random variation once it has settled.
        """
        return self.config.volatility / math.sqrt(2 * self.config.reversion)

    def simulated_time(self, now: float) -> datetime:
        """
        Returns the simulated local time for the given real time.
        """
        elapsed = (now - self._start) * self.config.time_scale
        return datetime.fromtimestamp(self._start + elapsed, UTC) + timedelta(
            hours=self.config.utc_offset_h
        )

    def _advance_drift(self, hours: float) -> None:
        """
        Moves the random variation forward by the given simulated hours.
        """
        decay = math.exp(-self.config.reversion * hours)
        spread = self._stationary_deviation() * math.sqrt(1 - decay**2)
        self._drift = self._drift * decay + spread * self._rng.gauss(0, 1)

    def daily_cycle(self, moment: datetime) -> float:
        """
        Returns the daily-cycle part of the value at the given simulated local time.
        """
        hour = moment.hour + moment.minute / 60 + moment.second / 3600
        angle = 2 * math.pi * (hour - self.config.peak_hour) / 24
        return self.config.daily_amplitude * math.cos(angle)

    async def get(
        self,
    ) -> list[Data]:
        """
        Returns the simulated value at the current time.

        Returns:
            The Data of the value, clamped to [minimum, maximum] and rounded to
            `decimals`.
        """
        now = self._clock()
        simulated_hours_passed = (
            max(now - self._last_read, 0) * self.config.time_scale / 3600
        )
        self._last_read = now
        has_time_passed = simulated_hours_passed > 0
        if has_time_passed:
            self._advance_drift(simulated_hours_passed)

        value = (
            self.config.mean + self.daily_cycle(self.simulated_time(now)) + self._drift
        )
        value = min(max(value, self.config.minimum), self.config.maximum)
        return [
            build_data_or_report_error(
                self.config.data_config, round(value, self.config.decimals)
            )
        ]
