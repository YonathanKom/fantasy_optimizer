"""SHIM — delegates to per_game, totals, merger. Delete after darko_pipeline.py migration.

DO NOT add new code here. Use services.per_game, services.totals, services.merger directly.
"""

import pandas as pd

from config.settings import AppSettings
from core.pipeline_data import PipelineData
from services.merger import merge_sources
from services.per_game import calculate_per_game
from services.totals import (
    apply_playoff_adjustments,
    apply_season_adjustments,
)
from utils.logging_config import get_logger

logger = get_logger(__name__)


class ProjectionCalculator:
    """Shim: preserves old interface while pipeline migrates to PipelineData."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    def merge_data_sources(  # noqa: PLR0913 — legacy signature, backward-compat shim
        self,
        yahoo_df: pd.DataFrame,
        mpg_df: pd.DataFrame,
        daily_df: pd.DataFrame,
        talent_df: pd.DataFrame,
        ninecat_df: pd.DataFrame,
        espn_injuries_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """Delegate to merger.merge_sources via PipelineData."""
        # Combine daily (Pace) + talent (per-100 stats) into a unified darko_df
        darko_cols = [c for c in talent_df.columns if c != "Player"]
        darko_df = pd.merge(
            talent_df[darko_cols],
            daily_df[["Player_Clean", "Pace"]],
            on="Player_Clean",
            how="left",
        )
        darko_df["Pace"] = darko_df["Pace"].fillna(100.0)
        data = PipelineData(
            yahoo=yahoo_df,
            mpg=mpg_df,
            darko=darko_df,
            ninecat=ninecat_df,
            injuries=espn_injuries_df,
        )
        df = merge_sources(data)
        calculate_per_game(df)
        return df

    def calculate_per_game_projections(self, df: pd.DataFrame) -> None:
        calculate_per_game(df)

    def apply_playoff_adjustments(
        self,
        df: pd.DataFrame,
        team_schedule: dict,  # type: ignore[type-arg]
        playoff_weeks: tuple,  # type: ignore[type-arg]
    ) -> None:
        apply_playoff_adjustments(df, team_schedule, playoff_weeks)

    def apply_season_adjustments(
        self,
        df: pd.DataFrame,
        team_schedule: dict,  # type: ignore[type-arg]
        playoff_weeks: tuple,  # type: ignore[type-arg]
    ) -> None:
        apply_season_adjustments(df, team_schedule, playoff_weeks)
