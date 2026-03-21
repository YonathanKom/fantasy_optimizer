"""Merge pipeline data sources into a single DataFrame."""

import pandas as pd

from core.pipeline_data import PipelineData
from utils.logging_config import get_logger

logger = get_logger(__name__)

_DARKO_STAT_COLS = [
    "FGA/100", "FG3A/100", "FG2%", "FG3%",
    "FTA/100", "FT%", "REB/100",
    "AST/100", "STL/100", "BLK/100", "TOV/100",
]


def merge_sources(data: PipelineData) -> pd.DataFrame:
    """Merge all sources; return DataFrame ready for per_game calculations."""
    base = _merge_yahoo_mpg(data.yahoo, data.mpg)
    base = _add_ninecat(base, data.ninecat)
    base = _merge_darko(base, data.darko)
    base = _merge_injuries(base, data.injuries)
    logger.info(f"Merged data: {len(base)} active players")
    return base


def _merge_yahoo_mpg(yahoo: pd.DataFrame, mpg: pd.DataFrame) -> pd.DataFrame:
    """Merge Yahoo and MPG data, filter for active players."""
    merged = pd.merge(yahoo, mpg[["Player_Clean", "MPG"]], on="Player_Clean", how="inner")
    active: pd.DataFrame = merged[(merged["GP"] > 0) & (merged["MPG"] > 0)].copy()
    logger.info(f"Active players after Yahoo+MPG merge: {len(active)}")
    return active


def _add_ninecat(base: pd.DataFrame, ninecat: pd.DataFrame) -> pd.DataFrame:
    """Add 9Cat position and rank columns to base DataFrame."""
    if not ninecat.empty:
        base = pd.merge(
            base, ninecat[["Player_Clean", "9Cat_Pos", "9Cat_Rank"]],
            on="Player_Clean", how="left",
        )
        base["9Cat_Pos"] = base["9Cat_Pos"].fillna("")
        base["9Cat_Rank"] = base["9Cat_Rank"].fillna("")
    else:
        base["9Cat_Pos"] = ""
        base["9Cat_Rank"] = ""
    return base


def _merge_darko(base: pd.DataFrame, darko: pd.DataFrame) -> pd.DataFrame:
    """Merge Darko Pace and stat columns; default Pace to 100.0 if missing."""
    base_pace: pd.DataFrame = pd.merge(base, darko[["Player_Clean", "Pace"]], on="Player_Clean", how="left")
    base_pace["Pace"] = base_pace["Pace"].fillna(100.0)
    stat_cols = ["Player_Clean"] + [c for c in _DARKO_STAT_COLS if c in darko.columns]
    result: pd.DataFrame = pd.merge(base_pace, darko[stat_cols], on="Player_Clean", how="inner")
    return result


def _merge_injuries(base: pd.DataFrame, injuries: pd.DataFrame) -> pd.DataFrame:
    """Add injury return date column if injuries data exists."""
    if injuries.empty:
        return base
    result: pd.DataFrame = base.merge(injuries[["Player_Clean", "Return_Date"]], on="Player_Clean", how="left")
    return result
