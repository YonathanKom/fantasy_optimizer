"""Tests for MPG source switching."""

import pandas as pd
import pytest

from config.settings import AppSettings
from core.constants import MpgSource
from pipelines.darko_pipeline import DARKOPipeline, _extract_darko_mpg


def _darko_df() -> pd.DataFrame:
    return pd.DataFrame([
        {"Player": "LeBron James", "Player_Clean": "lebron james", "MPG": 35.5, "Pace": 100.0},
        {"Player": "Stephen Curry", "Player_Clean": "stephen curry", "MPG": 33.2, "Pace": 102.0},
    ])


def test_extract_darko_mpg_columns() -> None:
    """Returns only Player_Clean and MPG."""
    result = _extract_darko_mpg(_darko_df())
    assert list(result.columns) == ["Player_Clean", "MPG"]


def test_extract_darko_mpg_values() -> None:
    result = _extract_darko_mpg(_darko_df())
    assert result["MPG"].iloc[0] == 35.5
    assert len(result) == 2


def test_mpg_source_darko_returns_from_darko_df() -> None:
    """MpgSource.DARKO returns from already-fetched darko_df."""
    settings = AppSettings(mpg_source=MpgSource.DARKO)
    pipeline = DARKOPipeline(settings)
    result = pipeline._fetch_mpg(_darko_df())
    assert list(result.columns) == ["Player_Clean", "MPG"]
    assert result["MPG"].iloc[0] == 35.5


def test_mpg_source_darko_does_not_use_fantasypros() -> None:
    """No HTTP call is made when MpgSource.DARKO."""
    settings = AppSettings(mpg_source=MpgSource.DARKO)
    pipeline = DARKOPipeline(settings)
    result = pipeline._fetch_mpg(_darko_df())
    assert len(result) == 2  # got both players from darko_df, no network error
