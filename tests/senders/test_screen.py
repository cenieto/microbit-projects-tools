import asyncio

import pytest

from microbit_projects_tools.models.data import Data, DataError, DataFloat, DataString
from microbit_projects_tools.senders.screen import ScreenSender, ScreenSenderConfig


def test_prints_one_line_per_data(capsys: pytest.CaptureFixture[str]) -> None:
    sender = ScreenSender(ScreenSenderConfig())
    data: list[Data] = [
        DataFloat(key="temperature", value=21.5, units="C"),
        DataString(key="letter", value="a"),
        DataError.from_exception("pressure", EOFError("p.txt is empty")),
    ]

    asyncio.run(sender.send(data))

    assert capsys.readouterr().out.splitlines() == [
        "temperature: 21.5 C",
        "letter: 'a'",
        "pressure: ERROR EOFError: p.txt is empty",
    ]


def test_empty_list_prints_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(ScreenSender(ScreenSenderConfig()).send([]))

    assert capsys.readouterr().out == ""
