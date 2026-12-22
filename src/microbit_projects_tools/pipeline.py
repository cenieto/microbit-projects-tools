import asyncio
import logging
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from microbit_projects_tools.models.data import Data
from microbit_projects_tools.readers.abcs import ReaderAbstract
from microbit_projects_tools.senders.abcs import SenderAbstract
from microbit_projects_tools.transformers.abcs import TransformerAbstract

log = logging.getLogger(__name__)


class DataPipelineConfig(BaseModel):
    """
    Configuration class for the DataPipeline.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    interval_s: float = Field(
        1.0,
        gt=0,
        description="Seconds between the start of two cycles.",
    )


class DataPipeline:
    """
    Reads data from a reader, passes it through the transformers and hands it to every
    sender, once per interval, forever.
    """

    def __init__(
        self,
        config: DataPipelineConfig,
        reader: ReaderAbstract[Data],
        senders: Sequence[SenderAbstract],
        transformers: Sequence[TransformerAbstract] = (),
    ):
        """
        Initializes the pipeline.

        Args:
            config: The configuration for the pipeline.
            reader: The reader to call on each cycle.
            senders: The senders that receive the data of each cycle.
            transformers: The transformers applied to the data of each cycle, in order;
                each one receives the output of the previous one.
        """
        self.config = config
        self.reader = reader
        self.senders = list(senders)
        self.transformers = list(transformers)

    async def run(self) -> None:
        """
        Runs cycles until cancelled (Ctrl+C cancels it when started with asyncio.run).

        A cycle starts every interval_s seconds, counted from the start of the previous
        one. If a cycle takes longer than that, the next one starts right away.
        """
        loop = asyncio.get_running_loop()
        next_start = loop.time()
        while True:
            await self.run_cycle()
            next_start += self.config.interval_s
            delay = next_start - loop.time()
            if delay < 0:
                log.warning("Cycle took %.3f s longer than interval_s", -delay)
                next_start = loop.time()
                delay = 0
            await asyncio.sleep(delay)

    async def run_cycle(self) -> None:
        """
        Reads once, applies the transformers in order and sends the result to every
        sender, concurrently.

        A sender that raises an Exception is logged and does not stop the others.
        """
        data = await self.reader.get()
        for transformer in self.transformers:
            data = await transformer.transform(data)
        results = await asyncio.gather(
            *(sender.send(data) for sender in self.senders),
            return_exceptions=True,
        )
        for sender, result in zip(self.senders, results, strict=True):
            if isinstance(result, Exception):
                log.error(
                    "Sender %s failed",
                    type(sender).__name__,
                    exc_info=result,
                )
            elif isinstance(result, BaseException):
                raise result
