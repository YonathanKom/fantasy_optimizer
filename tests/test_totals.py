"""Tests for playoff/season totals calculations."""

import pandas as pd
import pytest

from services.totals import convert_to_totals


def _proj_row(**overrides: float) -> dict:
    base = {
        "GP": 10.0,
        "3PM": 2.0,
        "PTS": 15.5,
        "REB": 5.0,
        "AST": 3.0,
        "STL": 1.0,
        "BLK": 0.5,
        "TOV": 2.0,
        "FGA": 8.0,
        "FTA": 3.0,
        "FGM": 4.0,
        "FTM": 2.0,
    }
    base.update(overrides)
    return base


def test_convert_to_totals_scales_by_gp() -> None:
    """Stats are multiplied by the gp_column value."""
    df = pd.DataFrame([_proj_row(GP=10.0)])
    df["Playoff_GP"] = 4.0
    convert_to_totals(df, gp_column="Playoff_GP")
    assert abs(df["PTS"].iloc[0] - 62.0) < 0.001  # 15.5 * 4
    assert abs(df["REB"].iloc[0] - 20.0) < 0.001  # 5.0 * 4


def test_convert_to_totals_updates_gp_column() -> None:
    """GP column is set to the gp_column value."""
    df = pd.DataFrame([_proj_row(GP=10.0)])
    df["Playoff_GP"] = 4.0
    convert_to_totals(df, gp_column="Playoff_GP")
    assert df["GP"].iloc[0] == 4.0


def test_convert_to_totals_skips_missing_cols() -> None:
    """Does not raise if a stat column is absent."""
    df = pd.DataFrame([{"GP": 10.0, "Playoff_GP": 4.0, "PTS": 15.0}])
    convert_to_totals(df, gp_column="Playoff_GP")  # REB etc. absent — no error
    assert abs(df["PTS"].iloc[0] - 60.0) < 0.001
