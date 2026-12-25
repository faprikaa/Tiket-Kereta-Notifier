"""Commands: output, exit codes, and the config that `init` writes."""

import json
import stat
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from notifier import stations, wizard
from notifier.cli import main
from notifier.config import load
from notifier.models import Train
from notifier.providers import TicketHubProvider, TiketKeretaApiProvider
from notifier.stations import Station
from notifier.telegram_client import TelegramClient

STATIONS = [Station("BD", "Bandung", "Bandung"), Station("KAC", "Kiaracondong", "Bandung"), Station("GMR", "Gambir", "Jakarta")]
SEARCH = ["search", "gmr", "bd", "2999-01-03"]


def answers(tickethub, tiketkeretaapi):
    def fetch(result):
        return AsyncMock(side_effect=result) if isinstance(result, Exception) else AsyncMock(return_value=(result, "t"))

    return (patch.object(TicketHubProvider, "_fetch", fetch(tickethub)),
            patch.object(TiketKeretaApiProvider, "_fetch", fetch(tiketkeretaapi)))


def test_search_survives_one_broken_provider(capsys):
    a, b = answers([Train("Argo", "07:00", availability="AVAILABLE", seats_left="3")], RuntimeError("HTTP 500"))
    with a, b:
        assert main([*SEARCH, "--json"]) == 0
        ok, broken = json.loads(capsys.readouterr().out)
        assert (ok["provider"], ok["error"], ok["trains"][0]["available"]) == ("tickethub", None, True)
        assert (broken["provider"], broken["error"], broken["trains"]) == ("tiketkeretaapi", "HTTP 500", [])
        assert main(SEARCH) == 0
    assert "3 seats" in capsys.readouterr().out


def test_search_fails_when_every_provider_fails():
    a, b = answers(RuntimeError("x"), RuntimeError("y"))
    with a, b:
        assert main(SEARCH) == 1


@pytest.mark.parametrize("argv", [
    ["search", "GMR", "BD", "2020-01-01"],
    ["search", "GMR", "BD", "2999-01-03", "--providers", "tidakada"],
    ["-c", "/tidak/ada.yml"],
    ["-c", "/tidak/ada.yml", "check"],
])
def test_user_mistakes_exit_with_2(argv, capsys):
    assert main(argv) == 2
    assert capsys.readouterr().err.startswith("❌")


def test_check_separates_a_wrong_token_from_an_outage(tmp_path, capsys):
    path = tmp_path / "c.yml"
    path.write_text(
        'telegram: {bot_token: "1:a", chat_id: "2"}\n'
        'trains: [{name: argo, origin: GMR, destination: BD, date: "2999-01-03", providers: [tickethub, tiketkeretaapi]}]\n'
    )
    argv = ["check", "-c", str(path)]
    a, b = answers([Train("Argo Bromo")], RuntimeError("HTTP 500"))
    with a, b, patch.object(TelegramClient, "get_chat", AsyncMock()):
        with patch.object(TelegramClient, "get_me", AsyncMock(return_value={"username": "bot"})):
            assert main(argv) == 0, "one working provider covers the train"
        with patch.object(TelegramClient, "get_me", AsyncMock(side_effect=RuntimeError("Unauthorized"))):
            assert main(argv) == 2
            assert "Unauthorized" in capsys.readouterr().err
        with patch.object(TelegramClient, "get_me", AsyncMock(side_effect=httpx.ConnectError("x"))):
            assert main(argv) == 1


def test_station_lookup():
    assert [s.code for s in stations.find(STATIONS, "bandung")] == ["BD", "KAC"]
    assert [s.code for s in stations.find(STATIONS, "bd")] == ["BD"], "an exact code wins"
    assert stations.find(STATIONS, "surabaya") == []


def test_init_writes_a_private_working_config(tmp_path):
    path = tmp_path / "config.yml"
    typed = iter(["", "y", "gambir", "bandung", "bd", "2020-01-01", "2999-01-03", "progo", "parahyangan", "350.000"])
    update = {"message": {"chat": {"id": 42, "first_name": "Budi"}}}
    a, b = answers([Train("Parahyangan (132)"), Train("Parahyangan (140)")], RuntimeError("x"))
    with a, b, patch("builtins.input", lambda _: next(typed)), \
         patch.object(wizard.getpass, "getpass", lambda _: "1:a"), \
         patch.object(TelegramClient, "get_me", AsyncMock(return_value={"username": "bot"})), \
         patch.object(TelegramClient, "get_updates", AsyncMock(return_value=[update])), \
         patch.object(stations, "fetch_stations", AsyncMock(return_value=STATIONS)):
        assert main(["init", "-c", str(path)]) == 0
        assert main(["init", "-c", str(path)]) == 2, "an existing config must never be overwritten"

    cfg = load(str(path))
    cfg.validate()
    train = cfg.trains[0]
    assert (cfg.telegram.chat_id, train.origin, train.destination, train.date) == ("42", "GMR", "BD", "2999-01-03")
    assert (train.name, train.max_price) == ("parahyangan", 350000)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600, "the file holds the bot token"


def test_init_works_without_the_station_list(tmp_path):
    typed = iter(["-100123", "gmr", "bd", "2999-01-03", "", ""])
    a, b = answers(RuntimeError("x"), RuntimeError("y"))
    with a, b, patch("builtins.input", lambda _: next(typed)), \
         patch.object(wizard.getpass, "getpass", lambda _: "1:a"), \
         patch.object(TelegramClient, "get_me", AsyncMock(return_value={"username": "bot"})), \
         patch.object(stations, "fetch_stations", AsyncMock(side_effect=httpx.ConnectError("x"))):
        assert main(["init", "-c", str(tmp_path / "c.yml")]) == 0
    train = load(str(tmp_path / "c.yml")).trains[0]
    assert (train.name, train.origin, train.max_price) == ("any", "GMR", 0)
