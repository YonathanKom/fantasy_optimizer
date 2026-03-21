"""Main DARKO data pipeline orchestration."""

from pathlib import Path

import pandas as pd

from config.settings import AppSettings
from core.constants import MpgSource
from services.data_fetchers.darko import DARKODownloader
from services.data_fetchers.fantasy_pros import FantasyProsMPGFetcher
from services.data_fetchers.nba_schedule import NBAScheduleFetcher
from services.data_fetchers.nine_cat import NineCatAPIFetcher
from services.data_fetchers.nine_cat_injuries import NineCatInjuryFetcher
from services.data_fetchers.yahoo import YahooFantasyScraper
from services.name_resolver import PlayerNameResolver
from services.projection_calculator import ProjectionCalculator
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
    1. Fetch static data (schedule, MPG, positions, Yahoo roster)
    2. Download DARKO projections via Selenium
    3. Normalize and resolve player names
    4. Merge data sources and calculate projections
    5. Export results
    """

    def __init__(self, settings: AppSettings):
        """
        Initialize pipeline.

        Args:
            settings: Application settings
        """
        self.settings = settings
        self.name_resolver = PlayerNameResolver(
            settings.alias_file, settings.ignored_matches_file
        )
        self.calculator = ProjectionCalculator(settings)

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
            # Phase 1: Fetch static data
            logger.info("\n[Phase 1] Fetching static data...")
            schedule_df = self._fetch_schedule()
            ninecat_df = self._fetch_ninecat()
            yahoo_df = self._fetch_yahoo()
            espn_injuries_df = self._fetch_espn_injuries()

            # Phase 2: Download DARKO data
            logger.info("\n[Phase 2] Downloading DARKO projections...")
            daily_path, talent_path = self._download_darko()

            # Phase 3: Load DARKO files
            logger.info("\n[Phase 3] Loading DARKO data...")
            daily_df = pd.read_csv(daily_path)
            talent_df = pd.read_csv(talent_path)

            # Phase 3b: Fetch MPG (after DARKO load for DARKO source)
            mpg_df = self._fetch_mpg(daily_df)

            # Phase 4: Name resolution
            logger.info("\n[Phase 4] Resolving player names...")
            master_names = self._resolve_names(
                yahoo_df, mpg_df, daily_df, talent_df, ninecat_df, espn_injuries_df
            )

            # Phase 5: Calculate projections
            logger.info("\n[Phase 5] Calculating projections...")
            final_df = self.calculator.merge_data_sources(
                yahoo_df, mpg_df, daily_df, talent_df, ninecat_df, espn_injuries_df
            )

            # Optional: Calculate Z-scores
            if calculate_z_scores:
                from services.statistical_analyzer import StatisticalAnalyzer

                analyzer = StatisticalAnalyzer()
                final_df = analyzer.calculate_z_scores(final_df, num_teams)

            # Phase 6: Export results
            logger.info("\n[Phase 6] Exporting results...")
            self._export_results(final_df)

            # Cleanup
            self._cleanup_files(daily_path, talent_path)

            logger.info("\n" + "=" * 60)
            logger.info("✓ Pipeline complete!")
            logger.info(f"  {len(final_df)} players processed")
            logger.info("=" * 60)

            return final_df

        except Exception as e:
            logger.error(f"Pipeline failed: {e}", exc_info=True)
            raise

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

            # Prepare DataFrame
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

    def _download_darko(self) -> tuple[Path, Path]:
        """Download DARKO projection files."""
        downloader = DARKODownloader(self.settings)
        return downloader.fetch()

    def _resolve_names(
        self,
        yahoo_df: pd.DataFrame,
        mpg_df: pd.DataFrame,
        daily_df: pd.DataFrame,
        talent_df: pd.DataFrame,
        ninecat_df: pd.DataFrame,
        espn_injuries_df: pd.DataFrame,
    ) -> set[str]:
        """
        Resolve player name discrepancies across data sources.

        Returns:
            Set of master (canonical) player names
        """
        # Master name set from Yahoo
        master_names = set(yahoo_df["Player_Clean"].dropna().unique())

        logger.info(f"Master name list: {len(master_names)} players")

        # Resolve each data source
        if not ninecat_df.empty:
            self.name_resolver.resolve_mismatches(ninecat_df, master_names, "9CAT API")

        if not espn_injuries_df.empty:
            self.name_resolver.resolve_mismatches(
                espn_injuries_df, master_names, "ESPN Injuries"
            )

        if not mpg_df.empty:
            self.name_resolver.resolve_mismatches(mpg_df, master_names, "FantasyPros")

        # Process DARKO data
        daily_df["Player_Clean"] = daily_df["Player"].apply(
            self.name_resolver.normalize_name
        )
        talent_df["Player_Clean"] = talent_df["Player"].apply(
            self.name_resolver.normalize_name
        )

        self.name_resolver.resolve_mismatches(daily_df, master_names, "DARKO Daily")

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

        # Add Z-score columns if they exist
        z_cols = [col for col in df.columns if col.startswith("z")]
        if z_cols:
            output_columns.extend(z_cols + ["Player_Value", "Rank"])

        # Filter to available columns
        available_cols = [c for c in output_columns if c in df.columns]

        # Create results DataFrame
        results = df[available_cols].copy()

        # Rename for clarity
        rename_map = {
            "team": "Team",
            "injury_status": "Status",
            "FG%_Proj": "FG%",
            "FT%_Proj": "FT%",
            "current_rank": "Yahoo_Rank",
        }
        results = results.rename(columns=rename_map)

        # Round numeric columns
        numeric_cols = results.select_dtypes(include=["float64", "float32"]).columns
        results[numeric_cols] = results[numeric_cols].round(6)
        results.sort_values("Rank", inplace=True)

        # Save
        save_csv(results, self.settings.output_file)

        logger.info(f"Results exported: {self.settings.output_file}")

    def _cleanup_files(self, *files: Path) -> None:
        """Remove temporary downloaded files."""
        logger.info("Cleaning up temporary files...")

        for filepath in files:
            if filepath and filepath.exists():
                try:
                    filepath.unlink()
                    logger.debug(f"Removed: {filepath.name}")
                except Exception as e:
                    logger.warning(f"Could not remove {filepath}: {e}")
