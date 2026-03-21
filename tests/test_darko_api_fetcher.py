"""Tests for DARKOApiFetcher."""

from __future__ import annotations

from typing import Any

import pytest

from config.settings import AppSettings
from core.exceptions import DataFetchError
from tests.conftest import FakeSession

EXPECTED_COLUMNS = [
    "Player",
    "team",
    "MPG",
    "Pace",
    "FGA/100",
    "FG3A/100",
    "FG2%",
    "FG3%",
    "FTA/100",
    "FT%",
    "REB/100",
    "AST/100",
    "STL/100",
    "BLK/100",
    "TOV/100",
]

# Synthetic fixture in index-deduplication format for all-threes player test
_ALL_THREES_RAW: dict[str, Any] = {
    "type": "data",
    "nodes": [
        None,
        {
            "type": "data",
            "data": [
                {"players": 1},  # index 0: root object
                [2],  # index 1: player list (one player at index 2)
                {  # index 2: player dict
                    "player_name": 3,
                    "team_name": 4,
                    "x_minutes": 5,
                    "x_pace": 6,
                    "x_fga_100": 7,
                    "x_fg3a_100": 7,  # same index as fga_100 → all threes
                    "x_fg_pct": 8,
                    "x_fg3_pct": 8,  # same index as fg_pct
                    "x_fta_100": 9,
                    "x_ft_pct": 10,
                    "x_orb_100": 11,
                    "x_drb_100": 11,
                    "x_ast_100": 12,
                    "x_stl_100": 13,
                    "x_blk_100": 14,
                    "x_tov_100": 15,
                },
                "Three-Only Guy",  # index 3
                "GSW",  # index 4
                25.0,  # index 5: x_minutes
                102.0,  # index 6: x_pace
                8.0,  # index 7: x_fga_100 == x_fg3a_100 → FG2% = 0
                0.40,  # index 8: x_fg_pct == x_fg3_pct
                2.0,  # index 9: x_fta_100
                0.85,  # index 10: x_ft_pct
                0.5,  # index 11: x_orb_100 == x_drb_100
                4.0,  # index 12: x_ast_100
                1.2,  # index 13: x_stl_100
                0.3,  # index 14: x_blk_100
                2.1,  # index 15: x_tov_100
            ],
        },
    ],
}


def _make_fetcher_with_raw(raw: dict[str, Any]) -> Any:
    """Create a DARKOApiFetcher whose session returns *raw* as JSON bytes."""
    import json as _json

    from services.data_fetchers.darko_api import DARKOApiFetcher
    from tests.conftest import FakeResponse

    class InlineSession:
        def get(self, url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(_json.dumps(raw).encode())

    settings = AppSettings()
    fetcher = DARKOApiFetcher.__new__(DARKOApiFetcher)
    fetcher.settings = settings
    fetcher.session = InlineSession()
    return fetcher


def _make_fetcher_with_fake_session() -> Any:
    """Create a DARKOApiFetcher backed by FakeSession fixture files."""
    from services.data_fetchers.darko_api import DARKOApiFetcher

    settings = AppSettings()
    fetcher = DARKOApiFetcher.__new__(DARKOApiFetcher)
    fetcher.settings = settings
    fetcher.session = FakeSession()
    return fetcher


class TestDARKOApiFetcher:
    """Tests for DARKOApiFetcher."""

    def test_fetch_returns_expected_columns(self) -> None:
        """DataFrame must contain all required fantasy-stat columns."""
        fetcher = _make_fetcher_with_fake_session()
        df = fetcher.fetch()
        for col in EXPECTED_COLUMNS:
            assert col in df.columns, f"Missing column: {col}"

    def test_fetch_returns_players(self) -> None:
        """DataFrame must be non-empty and Player column must not be null."""
        fetcher = _make_fetcher_with_fake_session()
        df = fetcher.fetch()
        assert len(df) > 0
        assert df["Player"].notna().all()

    def test_fg2_pct_in_valid_range(self) -> None:
        """FG2% must be between 0.0 and 1.0 (inclusive) for all players."""
        fetcher = _make_fetcher_with_fake_session()
        df = fetcher.fetch()
        assert (df["FG2%"] >= 0.0).all(), "FG2% has negative values"
        assert (df["FG2%"] <= 1.0).all(), "FG2% exceeds 1.0"

    def test_reb_100_is_non_negative(self) -> None:
        """REB/100 must be >= 0 for all players."""
        fetcher = _make_fetcher_with_fake_session()
        df = fetcher.fetch()
        assert (df["REB/100"] >= 0).all()

    def test_fg2_pct_zero_when_no_twos(self) -> None:
        """When all FGA are 3-pointers (FGA==FG3A), FG2% must be 0.0."""
        fetcher = _make_fetcher_with_raw(_ALL_THREES_RAW)
        df = fetcher.fetch()
        assert len(df) == 1
        assert df.loc[0, "Player"] == "Three-Only Guy"
        assert df.loc[0, "FG2%"] == 0.0

    def test_invalid_json_raises_datafetcherror(self) -> None:
        """Passing a payload without 'nodes' must raise DataFetchError."""
        fetcher = _make_fetcher_with_raw({"no_nodes": True})
        with pytest.raises(DataFetchError):
            fetcher.fetch()
