"""Main DARKO data pipeline orchestration."""

import pandas as pd

from config.settings import AppSettings
from core.constants import MpgSource
from core.pipeline_data import PipelineData
from services.data_fetchers.fantasy_pros import FantasyProsMPGFetcher
from services.data_fetchers.nba_schedule import NBAScheduleFetcher
from services.data_fetchers.nine_cat import NineCatAPIFetcher
from services.data_fetchers.nine_cat_injuries import NineCatInjuryFetcher
from services.data_fetchers.yahoo import YahooFantasyScraper
from services.merger import merge_sources
from services.name_resolver import PlayerNameResolver
from services.per_game import calculate_per_game
from utils.file_io import save_csv
from utils.logging_config import get_logger

logger = get_logger(__name__)


def _extract_darko_mpg(darko_df: pd.DataFrame) -> pd.DataFrame:
    """Extract MPG from already-fetched DARKO DataFrame. No HTTP call."""
    return darko_df[["Player_Clean", "MPG"]].copy()


class DARKOPipeline:
    """
    Orchestrates the complete data collection and projection pipeline.

    Workflow:
    1. Fetch DARKO projections via HTTP API
    2. Fetch MPG (DARKO or FantasyPros source)
    3. Fetch supporting data (schedule, ninecat, yahoo, injuries)
    4. Normalize and resolve player names
    5. Merge data sources and calculate projections
    6. Export results
    """

    def __init__(self, settings: AppSettings) -> None:
        """
        Initialize pipeline.

        Args:
            settings: Application settings
        """
        self.settings = settings
        self.name_resolver = PlayerNameResolver(
            settings.alias_file, settings.ignored_matches_file
        )

        logger.info("DARKO Pipeline initialized")

    def run(self, calculate_z_scores: bool = True, num_teams: int = 12) -> pd.DataFrame:
        """
        Execute the complete data pipeline.

        Args:
            calculate_z_scores: Whether to calculate Z-scores
            num_teams: Number of teams in league (for Z-scores)

        Returns:
            DataFrame with complete projections
        """
        logger.info("=" * 60)
        logger.info("DARKO FANTASY PROJECTION PIPELINE")
        logger.info("=" * 60)

        try:
            # Phase 1: Fetch DARKO first (needed for MPG dispatch)
            logger.info("\n[Phase 1] Fetching DARKO projections...")
            darko_df = self._fetch_darko()
            darko_df["Player_Clean"] = darko_df["Player"].apply(
                self.name_resolver.normalize_name
            )

            # Phase 2: MPG dispatch (may use darko_df)
            logger.info("\n[Phase 2] Fetching MPG...")
            mpg_df = self._fetch_mpg(darko_df)

            # Phase 3-6: Remaining sources
            logger.info("\n[Phase 3] Fetching supporting data...")
            ninecat_df = self._fetch_ninecat()
            yahoo_df = self._fetch_yahoo()
            espn_injuries_df = self._fetch_espn_injuries()
            self._fetch_schedule()  # retained for side-effects (schedule cache)

            # Phase 7: Name resolution
            logger.info("\n[Phase 7] Resolving player names...")
            master_names = self._resolve_names(
                yahoo_df, darko_df, ninecat_df, espn_injuries_df
            )
            if self.settings.mpg_source == MpgSource.FANTASYPROS:
                self.name_resolver.resolve_mismatches(
                    mpg_df, master_names, "FantasyPros"
                )

            # Phase 8: Merge + calculate
            logger.info("\n[Phase 8] Calculating projections...")
            data = PipelineData(
                yahoo=yahoo_df,
                mpg=mpg_df,
                darko=darko_df,
                ninecat=ninecat_df,
                injuries=espn_injuries_df,
            )
            final_df = merge_sources(data)
            calculate_per_game(final_df)

            if calculate_z_scores:
                from services.statistical_analyzer import StatisticalAnalyzer

                analyzer = StatisticalAnalyzer()
                final_df = analyzer.calculate_z_scores(final_df, num_teams)

            # Phase 9: Export
            logger.info("\n[Phase 9] Exporting results...")
            self._export_results(final_df)

            logger.info("\n" + "=" * 60)
            logger.info("✓ Pipeline complete!")
            logger.info(f"  {len(final_df)} players processed")
            logger.info("=" * 60)
            return final_df

        except Exception as e:
            logger.error(f"Pipeline failed: {e}", exc_info=True)
            raise

    def _fetch_darko(self) -> pd.DataFrame:
        """Fetch unified DARKO projections from darko.app API."""
        from services.data_fetchers.darko_api import DARKOApiFetcher

        with DARKOApiFetcher(self.settings) as fetcher:
            return fetcher.fetch()

    def _fetch_schedule(self) -> pd.DataFrame:
        """Fetch NBA schedule."""
        fetcher = NBAScheduleFetcher(self.settings)
        return fetcher.fetch_and_save()

    def _fetch_mpg(self, darko_df: pd.DataFrame) -> pd.DataFrame:
        """Return MPG DataFrame from configured source."""
        if self.settings.mpg_source == MpgSource.DARKO:
            return _extract_darko_mpg(darko_df)
        return self._fetch_fantasypros_mpg()

    def _fetch_fantasypros_mpg(self) -> pd.DataFrame:
        """Fetch MPG from FantasyPros (original behaviour)."""
        with FantasyProsMPGFetcher(self.settings) as fetcher:
            df = fetcher.fetch()
            df["Player_Clean"] = df["Player"].apply(self.name_resolver.normalize_name)
            return df

    def _fetch_ninecat(self) -> pd.DataFrame:
        """Fetch player data from 9CAT API."""
        with NineCatAPIFetcher(self.settings) as fetcher:
            df = fetcher.fetch()
            if not df.empty:
                df["Player_Clean"] = df["Name"].apply(self.name_resolver.normalize_name)
            return df

    def _fetch_yahoo(self) -> pd.DataFrame:
        """Fetch Yahoo Fantasy player data."""
        with YahooFantasyScraper(self.settings) as scraper:
            df = scraper.scrape_and_save()

            df = df.rename(
                columns={"name": "Player", "gp": "GP", "position": "Yahoo_Pos"}
            )

            df["Player_Clean"] = df["Player"].apply(self.name_resolver.normalize_name)
            df["GP"] = pd.to_numeric(df["GP"], errors="coerce").fillna(0)

            return df

    def _fetch_espn_injuries(self) -> pd.DataFrame:
        """Fetch ESPN injury data."""
        with NineCatInjuryFetcher(self.settings) as fetcher:
            df = fetcher.fetch()
            if not df.empty:
                df["Player_Clean"] = df["Player"].apply(
                    self.name_resolver.normalize_name
                )
            return df

    def _resolve_names(
        self,
        yahoo_df: pd.DataFrame,
        darko_df: pd.DataFrame,
        ninecat_df: pd.DataFrame,
        espn_injuries_df: pd.DataFrame,
    ) -> set[str]:
        """Resolve player name discrepancies across data sources."""
        master_names = set(yahoo_df["Player_Clean"].dropna().unique())
        logger.info(f"Master name list: {len(master_names)} players")

        self.name_resolver.resolve_mismatches(darko_df, master_names, "DARKO")

        if not ninecat_df.empty:
            self.name_resolver.resolve_mismatches(ninecat_df, master_names, "9CAT API")
        if not espn_injuries_df.empty:
            self.name_resolver.resolve_mismatches(
                espn_injuries_df, master_names, "ESPN Injuries"
            )

        return master_names

    def _export_results(self, df: pd.DataFrame) -> None:
        """Export final projections to CSV."""
        output_columns = [
            "Player",
            "team",
            "injury_status",
            "Return_Date",
            "Yahoo_Pos",
            "9Cat_Pos",
            "current_rank",
            "9Cat_Rank",
            "GP",
            "MPG",
            "FG%_Proj",
            "FGA",
            "FT%_Proj",
            "FTA",
            "3PM",
            "PTS",
            "REB",
            "AST",
            "STL",
            "BLK",
            "TOV",
        ]

        z_cols = [col for col in df.columns if col.startswith("z")]
        if z_cols:
            output_columns.extend(z_cols + ["Player_Value", "Rank"])

        available_cols = [c for c in output_columns if c in df.columns]
        results = df[available_cols].copy()

        rename_map = {
            "team": "Team",
            "injury_status": "Status",
            "FG%_Proj": "FG%",
            "FT%_Proj": "FT%",
            "current_rank": "Yahoo_Rank",
        }
        results = results.rename(columns=rename_map)

        numeric_cols = results.select_dtypes(include=["float64", "float32"]).columns
        results[numeric_cols] = results[numeric_cols].round(6)
        results.sort_values("Rank", inplace=True)

        save_csv(results, self.settings.output_file)

        logger.info(f"Results exported: {self.settings.output_file}")
