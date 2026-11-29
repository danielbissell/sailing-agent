"""Shared test setup. Tests never touch the live API."""
import json
from pathlib import Path

import pytest

import sailing.forecast as forecast

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(date: str) -> dict:
    return json.loads((FIXTURES / f"openmeteo_{date}.json").read_text())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any test that tries to reach the internet fails loudly."""
    def blocked(*args, **kwargs):
        raise RuntimeError("tests must not call the live API; use a fixture")
    monkeypatch.setattr(forecast.urllib.request, "urlopen", blocked)
    forecast._download.cache_clear()


@pytest.fixture
def use_fixtures(monkeypatch):
    """Make _download return the saved payload for a date instead of calling the API."""
    monkeypatch.setattr(forecast, "_download", load_fixture)
