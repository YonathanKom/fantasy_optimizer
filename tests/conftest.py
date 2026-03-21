"""Shared test fixtures and fake HTTP session."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"

_URL_TO_FIXTURE: dict[str, str] = {
    "https://www.darko.app/__data.json": "darko_data.json",
    "https://www.fantasypros.com/nba/projections/avg-ros-overall.php": "fantasypros.html",
    "https://api.9cat.co.il/sports/players": "ninecat_players.json",
    "https://api.9cat.co.il/sports/players/injuries": "ninecat_injuries.json",
    "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json": "nba_schedule.json",
}


def fixture_for(url: str) -> bytes:
    """Return fixture bytes for a given URL (query string stripped)."""
    base_url = url.split("?")[0]
    filename = _URL_TO_FIXTURE.get(base_url)
    if filename is None:
        raise ValueError(f"No fixture registered for URL: {url}")
    return (FIXTURES_DIR / filename).read_bytes()


class FakeResponse:
    """Minimal requests.Response stand-in backed by fixture bytes."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def json(self) -> Any:
        return json.loads(self._data)

    @property
    def text(self) -> str:
        return self._data.decode()

    def raise_for_status(self) -> None:
        pass  # fixtures always succeed


class FakeSession:
    """Real session-like object that serves fixture files instead of network."""

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(fixture_for(url))


@pytest.fixture()
def fake_session() -> FakeSession:
    return FakeSession()
