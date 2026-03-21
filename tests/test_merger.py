"""Tests for data source merging."""

import pandas as pd

from core.pipeline_data import PipelineData
from services.merger import merge_sources


def _yahoo() -> pd.DataFrame:
    return pd.DataFrame([
        {"Player": "LeBron James", "Player_Clean": "lebron james",
         "GP": 50, "Yahoo_Pos": "SF", "current_rank": 3},
        {"Player": "John Doe", "Player_Clean": "john doe",
         "GP": 0, "Yahoo_Pos": "PG", "current_rank": 99},
    ])


def _mpg() -> pd.DataFrame:
    return pd.DataFrame([{"Player_Clean": "lebron james", "MPG": 35.5}])


def _darko() -> pd.DataFrame:
    return pd.DataFrame([{
        "Player": "LeBron James", "Player_Clean": "lebron james",
        "team": "LAL", "MPG": 35.5, "Pace": 100.2,
        "FGA/100": 17.8, "FG3A/100": 5.2, "FG2%": 0.55, "FG3%": 0.35,
        "FTA/100": 5.1, "FT%": 0.75,
        "REB/100": 9.0, "AST/100": 8.9, "STL/100": 1.1,
        "BLK/100": 0.6, "TOV/100": 3.2,
    }])


def _data(**overrides: object) -> PipelineData:
    base: dict[str, object] = {
        "yahoo": _yahoo(), "mpg": _mpg(), "darko": _darko(),
        "ninecat": pd.DataFrame(), "injuries": pd.DataFrame(),
    }
    base.update(overrides)
    return PipelineData(**base)  # type: ignore


def test_active_player_present() -> None:
    df = merge_sources(_data())
    assert "lebron james" in df["Player_Clean"].values


def test_inactive_player_dropped() -> None:
    """Players with GP=0 are excluded."""
    df = merge_sources(_data())
    assert "john doe" not in df["Player_Clean"].values


def test_player_without_mpg_dropped() -> None:
    """Inner join: players not in mpg are excluded."""
    mpg_no_lebron = pd.DataFrame(columns=["Player_Clean", "MPG"])
    df = merge_sources(_data(mpg=mpg_no_lebron))
    assert len(df) == 0


def test_missing_ninecat_adds_empty_pos() -> None:
    df = merge_sources(_data())
    assert "9Cat_Pos" in df.columns
    assert df["9Cat_Pos"].iloc[0] == ""


def test_ninecat_position_merged() -> None:
    ninecat = pd.DataFrame([{"Player_Clean": "lebron james", "9Cat_Pos": "SF", "9Cat_Rank": 4}])
    df = merge_sources(_data(ninecat=ninecat))
    assert df["9Cat_Pos"].iloc[0] == "SF"


def test_pace_filled_when_missing() -> None:
    """Missing Pace defaults to 100.0."""
    darko_no_pace = _darko().drop(columns=["Pace"])
    darko_no_pace["Pace"] = None  # simulate missing
    df = merge_sources(_data(darko=darko_no_pace))
    # Pace defaults to 100.0 when null
    assert df["Pace"].iloc[0] == 100.0


def test_injuries_merged_when_present() -> None:
    injuries = pd.DataFrame([{"Player_Clean": "lebron james", "Return_Date": "2026-04-01"}])
    df = merge_sources(_data(injuries=injuries))
    assert "Return_Date" in df.columns
    assert df["Return_Date"].iloc[0] == "2026-04-01"
