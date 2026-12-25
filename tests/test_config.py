"""config.yml rules, and the copies of the provider list outside the code."""

import asyncio
import json
import logging
import re
from pathlib import Path

import pytest
import yaml

from notifier import app
from notifier.config import ConfigError, load
from notifier.models import Train
from notifier.providers import PROVIDERS

ROOT = Path(__file__).resolve().parent.parent
YAML_BLOCKS = [
    pytest.param(block, id=f"{doc.name}-{n}")
    for doc in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    for n, block in enumerate(re.findall(r"```yaml\n(.*?)```", doc.read_text(encoding="utf-8"), re.S), 1)
]


def config(tmp_path, *trains: dict, telegram: dict | None = None):
    base = {"origin": "lpn", "destination": "ckr", "date": "2999-01-03", "providers": ["tickethub"]}
    path = tmp_path / "config.yml"
    path.write_text(yaml.safe_dump({
        "telegram": telegram or {"bot_token": "1:a", "chat_id": "2"},
        "trains": [{"name": "Bengawan", **base, **t} for t in trains],
    }))
    return load(str(path))


def test_valid_config(tmp_path):
    cfg = config(tmp_path, {"providers": ["tickethub", {"name": "traveloka", "proxy_url": "socks5h://x:1"}]})
    cfg.validate()
    assert [(f.provider_name, f.proxy_url) for f in cfg.flat_trains] == [("tickethub", ""), ("traveloka", "socks5h://x:1")]
    assert cfg.trains[0].origin == "LPN", "station codes are accepted in lower case"


@pytest.mark.parametrize("train, message", [
    ({"origin": ""}, "origin"),
    ({"date": "03-01-2999"}, "YYYY-MM-DD"),
    ({"providers": []}, "providers"),
    ({"providers": ["tidakada"]}, "tickethub"),
])
def test_mistakes_are_explained(tmp_path, train, message):
    with pytest.raises(ConfigError, match=message):
        config(tmp_path, train).validate()


def test_example_credentials_do_not_count_as_filled_in(tmp_path):
    cfg = config(tmp_path, {}, telegram={"bot_token": "YOUR_BOT_TOKEN", "chat_id": "1"})
    with pytest.raises(ConfigError, match="bot_token"):
        cfg.validate()


def test_missing_file_points_to_init(tmp_path):
    with pytest.raises(ConfigError, match="init"):
        load(str(tmp_path / "none.yml"))


def test_past_trains_are_dropped_without_stopping_the_rest(tmp_path):
    cfg = config(tmp_path, {"date": "2020-01-01"}, {})
    assert [t.date for t in cfg.drop_past_trains()] == ["2020-01-01"]
    assert [f.date for f in cfg.flat_trains] == ["2999-01-03"]
    with pytest.raises(ConfigError, match="sudah lewat"):
        config(tmp_path, {"date": "2020-01-01"}).drop_past_trains()


class FakeProvider:
    provider_key = "fake"

    def __init__(self, result):
        self.result = result

    async def search_all(self):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_startup_validation(tmp_path):
    cfg = config(tmp_path, {"providers": ["tickethub", "traveloka"]})
    down, found, other = FakeProvider(RuntimeError("HTTP 500")), [Train("BENGAWAN (282)")], [Train("Progo")]

    def validate(*results):
        providers = [r if isinstance(r, FakeProvider) else FakeProvider(r) for r in results]
        return asyncio.run(app.validate_trains_exist(logging.getLogger("t"), providers, cfg))

    assert validate(down, found) == []
    assert "HTTP 500" in validate(down, down)[0], "an outage must not stop the bot"
    assert validate(down, other), "the train may exist on the provider that is down"
    with pytest.raises(app.StartupError, match="Progo"):
        validate(other, other)


def test_schema_lists_every_provider():
    train = json.loads((ROOT / "config.schema.json").read_text())["properties"]["trains"]["items"]["properties"]
    plain, with_proxy = train["providers"]["items"]["oneOf"]
    for enum in (plain["enum"], with_proxy["properties"]["name"]["enum"], train["provider"]["enum"]):
        assert set(enum) == set(PROVIDERS)


def test_docs_describe_every_provider():
    text = (ROOT / "docs/provider.md").read_text(encoding="utf-8")
    assert [key for key in PROVIDERS if f"| `{key}`" not in text] == []


@pytest.mark.parametrize("block", [*YAML_BLOCKS, pytest.param((ROOT / "config.yml.example").read_text(encoding="utf-8"), id="example")])
def test_documented_configs_are_valid(tmp_path, block):
    path = tmp_path / "config.yml"
    path.write_text(block.replace("YOUR_BOT_TOKEN", "1:a").replace("YOUR_CHAT_ID", "2"), encoding="utf-8")
    load(str(path)).validate()
