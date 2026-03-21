"""Playoff and season total calculations."""

import pandas as pd

from utils.logging_config import get_logger

logger = get_logger(__name__)

_STAT_COLS = ["3PM", "PTS", "REB", "AST", "STL", "BLK", "TOV", "FGA", "FTA", "FGM", "FTM"]


def convert_to_totals(df: pd.DataFrame, gp_column: str) -> None:
    """Multiply per-game stats by gp_column in-place; update GP."""
    for col in _STAT_COLS:
        if col in df.columns:
            df[col] = df[col] * df[gp_column]
    df["GP"] = df[gp_column]


def apply_playoff_adjustments(
    df: pd.DataFrame,
    team_schedule: dict[str, dict[int, int]],
    playoff_weeks: tuple[int, ...],
) -> None:
    """Convert per-game projections to playoff totals in-place."""
    logger.info(f"Applying playoff adjustments for weeks {playoff_weeks}")
    if "Team" not in df.columns:
        logger.warning("Cannot apply adjustments: 'Team' column missing")
        return
    df["Playoff_GP"] = df.apply(
        lambda row: _calc_playoff_gp(row, team_schedule, playoff_weeks), axis=1
    )
    _ensure_fg_ft_made(df)
    df["GP_Original"] = df["GP"]
    convert_to_totals(df, gp_column="Playoff_GP")
    logger.info("Stats converted to playoff totals")


def apply_season_adjustments(
    df: pd.DataFrame,
    team_schedule: dict[str, dict[int, int]],
    playoff_weeks: tuple[int, ...],
) -> None:
    """Convert per-game projections to season-remaining totals in-place."""
    logger.info("Applying total remaining season adjustments")
    last_week = max(playoff_weeks)
    result = df.apply(
        lambda row: _calc_season_gp(row, team_schedule, last_week),
        axis=1,
        result_type="expand",
    )
    df[["Season_GP", "Games_Until_End"]] = result
    df["GP_Original"] = df["GP"]
    _ensure_fg_ft_made(df)
    convert_to_totals(df, gp_column="Season_GP")


def _ensure_fg_ft_made(df: pd.DataFrame) -> None:
    if "FGM" not in df.columns and "FG%" in df.columns:
        df["FGM"] = df["FGA"] * df["FG%"]
    if "FTM" not in df.columns and "FT%" in df.columns:
        df["FTM"] = df["FTA"] * df["FT%"]


def _calc_playoff_gp(
    row: pd.Series,
    team_schedule: dict[str, dict[int, int]],
    playoff_weeks: tuple[int, ...],
) -> float:
    team = row.get("Team")
    gp_remaining: float = float(row.get("GP", 0))
    status: str = str(row.get("Status", ""))
    if pd.isna(team) or team not in team_schedule:
        return 0.0
    schedule = team_schedule[team]
    games_during = sum(schedule.get(w, 0) for w in playoff_weeks)
    total_games = sum(schedule.values())
    last_week = max(playoff_weeks)
    games_after = sum(v for w, v in schedule.items() if w > last_week)
    ratio_gp = games_during * gp_remaining / total_games
    relevant_gp = max(0, gp_remaining - games_after) if status == "INJ" else ratio_gp
    return min(relevant_gp, games_during)


def _calc_season_gp(
    row: pd.Series,
    team_schedule: dict[str, dict[int, int]],
    end_week: int,
) -> tuple[float, int]:
    team = row.get("Team")
    gp_remaining: float = float(row.get("GP", 0))
    status: str = str(row.get("Status", ""))
    if pd.isna(team) or team not in team_schedule:
        return 0.0, 0
    schedule = team_schedule[team]
    games_until = sum(v for w, v in schedule.items() if w <= end_week)
    games_after = sum(v for w, v in schedule.items() if w > end_week)
    total = sum(schedule.values())
    ratio_gp = gp_remaining * games_until / total
    season_gp = min(gp_remaining - games_after, games_until) if status == "INJ" else ratio_gp
    return season_gp, games_until
