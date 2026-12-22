"""
Command line of the weather station of microbit-projects.

    estacion-thingspeak fichero --canal 1234567 --clave CLAVE --fichero datos.txt

Reads the file downloaded from the MakeCode console and uploads one line to ThingSpeak
every --intervalo seconds, until Ctrl+C. The messages are in Spanish: the users are
children of about 11 who follow the instructions of microbit-projects.
"""

import argparse
import asyncio
import logging
import os
from collections.abc import Sequence
from pathlib import Path

import httpx

from microbit_projects_tools.pipeline import DataPipeline
from microbit_projects_tools.upload import (
    DEFAULT_INTERVAL_S,
    MINIMUM_INTERVAL_S,
    STATION_FIELDS,
    build_upload_pipeline,
)

PROGRAM_NAME = "estacion-thingspeak"
API_KEY_ENV = "THINGSPEAK_API_KEY"


def interval(text: str) -> float:
    """
    Parses --intervalo, refusing values below what ThingSpeak accepts.
    """
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"no es un número: {text!r}") from None
    if value < MINIMUM_INTERVAL_S:
        raise argparse.ArgumentTypeError(
            f"tiene que ser {MINIMUM_INTERVAL_S:g} o más: ThingSpeak tira los datos "
            "que llegan más deprisa"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    """
    Returns the parser of the command line.
    """
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Sube a ThingSpeak las medidas de la estación meteorológica.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="ORDEN")

    file_command = commands.add_parser(
        "fichero",
        help="sube las líneas del fichero descargado de la consola de MakeCode",
        description="Lee el fichero descargado de la consola de MakeCode y sube una "
        "línea a ThingSpeak cada --intervalo segundos. Si el fichero crece, sube "
        "también las líneas nuevas. Pulsa Ctrl+C para parar.",
    )
    file_command.add_argument(
        "--canal",
        type=int,
        required=True,
        help="número del canal de ThingSpeak (Channel ID)",
    )
    file_command.add_argument(
        "--clave",
        help="clave de escritura del canal (Write API Key); si no se pone, se usa la "
        f"variable de entorno {API_KEY_ENV}",
    )
    file_command.add_argument(
        "--fichero",
        type=Path,
        required=True,
        help="fichero con las líneas de la micro:bit",
    )
    file_command.add_argument(
        "--intervalo",
        type=interval,
        default=DEFAULT_INTERVAL_S,
        help=f"segundos entre dos subidas (por defecto {DEFAULT_INTERVAL_S:g}, "
        f"mínimo {MINIMUM_INTERVAL_S:g})",
    )
    return parser


def print_entry(entry: str, fields: dict[str, str]) -> None:
    """
    Tells the user that ThingSpeak stored an update.
    """
    print(f"Entrada {entry} subida", flush=True)


def build_file_pipeline(
    channel_id: int,
    api_key: str,
    file_path: Path,
    interval_s: float = DEFAULT_INTERVAL_S,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DataPipeline:
    """
    Builds the pipeline that uploads the lines of a MakeCode file to ThingSpeak.

    The fields are those of the channel of microbit-projects (STATION_FIELDS); see
    upload.build_upload_pipeline.

    Args:
        channel_id: The ThingSpeak channel.
        api_key: The write API key of the channel.
        file_path: The file downloaded from the MakeCode console.
        interval_s: Seconds between two uploads.
        transport: HTTP transport for ThingSpeak; tests pass an httpx.MockTransport.
    """
    return build_upload_pipeline(
        api_key=api_key,
        file_path=file_path,
        fields=STATION_FIELDS,
        interval_s=interval_s,
        channel_id=channel_id,
        transport=transport,
        on_entry=print_entry,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """
    Runs the command line until Ctrl+C.

    Returns:
        The exit status: 0 after Ctrl+C. Wrong arguments exit with status 2.
    """
    parser = build_parser()
    arguments = parser.parse_args(argv)

    api_key = arguments.clave or os.environ.get(API_KEY_ENV)
    if not api_key:
        parser.error(f"falta la clave: usa --clave o la variable {API_KEY_ENV}")
    if not arguments.fichero.is_file():
        parser.error(f"no encuentro el fichero {arguments.fichero}")

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    pipeline = build_file_pipeline(
        channel_id=arguments.canal,
        api_key=api_key,
        file_path=arguments.fichero,
        interval_s=arguments.intervalo,
    )
    print(
        f"Subiendo {arguments.fichero} al canal {arguments.canal}, una línea cada "
        f"{arguments.intervalo:g} segundos. Pulsa Ctrl+C para parar.",
        flush=True,
    )
    try:
        asyncio.run(pipeline.run())
    except KeyboardInterrupt:
        print("Parado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
