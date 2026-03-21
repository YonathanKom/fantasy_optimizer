"""Per-game fantasy stat calculations using the possession formula."""

import pandas as pd


def calculate_per_game(df: pd.DataFrame) -> None:
    """Calculate per-game stats in-place using Pace * (MPG/48) possessions.

    Requires columns: MPG, Pace, FGA/100, FG3A/100, FG2%, FG3%,
                      FTA/100, FT%, REB/100, AST/100, STL/100, BLK/100, TOV/100
    Adds columns:     Total_Poss, 3PM, 3PA, 2PM, FGM, FGA, FG%_Proj,
                      FTM, FTA, FT%_Proj, PTS, REB, AST, STL, BLK, TOV
    """
    df["Total_Poss"] = df["Pace"] * (df["MPG"] / 48.0)
    factor = df["Total_Poss"] / 100.0
    _calc_shooting(df, factor)
    _calc_counting(df, factor)


def _calc_shooting(df: pd.DataFrame, factor: pd.Series) -> None:
    df["3PM"] = df["FG3A/100"] * df["FG3%"] * factor
    df["3PA"] = df["FG3A/100"] * factor
    df["2PM"] = (df["FGA/100"] - df["FG3A/100"]) * df["FG2%"] * factor
    df["FGM"] = df["3PM"] + df["2PM"]
    df["FGA"] = df["3PA"] + (df["FGA/100"] - df["FG3A/100"]) * factor
    df["FG%_Proj"] = (df["FGM"] / df["FGA"]).where(df["FGA"] > 0, 0.0)
    df["FTM"] = df["FTA/100"] * df["FT%"] * factor
    df["FTA"] = df["FTA/100"] * factor
    df["FT%_Proj"] = (df["FTM"] / df["FTA"]).where(df["FTA"] > 0, 0.0)
    df["PTS"] = (3 * df["3PM"]) + (2 * df["2PM"]) + df["FTM"]


def _calc_counting(df: pd.DataFrame, factor: pd.Series) -> None:
    for stat in ["REB", "AST", "STL", "BLK", "TOV"]:
        df[stat] = df[f"{stat}/100"] * factor
