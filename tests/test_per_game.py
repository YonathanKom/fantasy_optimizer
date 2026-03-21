"""Tests for per-game projection calculations."""

import pandas as pd
import pytest

from services.per_game import calculate_per_game


def _row(**overrides: float) -> dict:
    base = {
        "MPG": 30.0,
        "Pace": 100.0,
        "FGA/100": 20.0,
        "FG3A/100": 8.0,
        "FG2%": 0.50,
        "FG3%": 0.40,
        "FTA/100": 4.0,
        "FT%": 0.80,
        "REB/100": 8.0,
        "AST/100": 5.0,
        "STL/100": 1.0,
        "BLK/100": 0.5,
        "TOV/100": 3.0,
    }
    base.update(overrides)
    return base


def test_possession_factor() -> None:
    """Total_Poss = Pace * (MPG / 48)."""
    df = pd.DataFrame([_row(MPG=30.0, Pace=100.0)])
    calculate_per_game(df)
    # 100 * (30/48) = 62.5
    assert abs(df["Total_Poss"].iloc[0] - 62.5) < 0.001


def test_three_pointers() -> None:
    """3PM = FG3A/100 * FG3% * factor."""
    df = pd.DataFrame([_row()])
    calculate_per_game(df)
    # factor = 62.5/100 = 0.625; 3PM = 8 * 0.4 * 0.625 = 2.0
    assert abs(df["3PM"].iloc[0] - 2.0) < 0.001


def test_points() -> None:
    """PTS = 3*3PM + 2*2PM + FTM."""
    df = pd.DataFrame([_row()])
    calculate_per_game(df)
    # 2PM = (20-8)*0.5*0.625 = 3.75; FTM = 4*0.8*0.625 = 2.0
    # PTS = 3*2 + 2*3.75 + 2.0 = 6 + 7.5 + 2 = 15.5
    assert abs(df["PTS"].iloc[0] - 15.5) < 0.01


def test_counting_stats() -> None:
    """REB, AST, STL, BLK, TOV are scaled by possession factor."""
    df = pd.DataFrame([_row()])
    calculate_per_game(df)
    # REB = 8 * 0.625 = 5.0  (REB/100 default is 8.0)
    assert abs(df["REB"].iloc[0] - 5.0) < 0.001


def test_zero_fga_gives_zero_fg_pct() -> None:
    df = pd.DataFrame([_row(**{"FGA/100": 0.0, "FG3A/100": 0.0})])
    calculate_per_game(df)  # must not raise
    assert df["FG%_Proj"].iloc[0] == 0.0


def test_zero_fta_gives_zero_ft_pct() -> None:
    df = pd.DataFrame([_row(**{"FTA/100": 0.0})])
    calculate_per_game(df)  # must not raise
    assert df["FT%_Proj"].iloc[0] == 0.0


def test_output_columns_present() -> None:
    df = pd.DataFrame([_row()])
    calculate_per_game(df)
    for col in ["3PM", "PTS", "REB", "AST", "STL", "BLK", "TOV", "FG%_Proj", "FT%_Proj"]:
        assert col in df.columns, f"Missing column: {col}"
