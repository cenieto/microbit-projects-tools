"""
Runs the data pipeline described by the settings until Ctrl+C.

Run inside the container with: python -m roby.main
"""

import asyncio
import logging

from roby.builder import build_pipeline
from roby.settings import Settings


def main() -> None:
    """
    Loads the settings, builds the pipeline and runs it until Ctrl+C.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    pipeline = build_pipeline(Settings())
    try:
        asyncio.run(pipeline.run())
    except KeyboardInterrupt:
        print("Stopped.")


is_run_as_script = __name__ == "__main__"
if is_run_as_script:
    main()
