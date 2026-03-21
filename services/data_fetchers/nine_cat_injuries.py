"""9CAT injury data fetcher."""

from typing import Any

import pandas as pd

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class NineCatInjuryFetcher(DataFrameFetcher):
    """Fetches injury data including return dates from the 9CAT API."""

    def __init__(self, settings: AppSettings):
        super().__init__(settings)

    def fetch(self) -> pd.DataFrame:
        """
        Fetch injury data from 9CAT API.

        Workflow:
        1. Fetch the players endpoint to build an ID → name map.
        2. Fetch the injuries endpoint.
        3. Join on player ID and return a normalised DataFrame.

        Returns:
            DataFrame with columns: Player, Status, Return_Date, Comment
        """
        logger.info("Fetching injury data from 9CAT API...")

        try:
            id_to_name = self._fetch_player_id_map()
            injury_data = self._fetch_injuries(id_to_name)

            if not injury_data:
                logger.warning("No injury data found in 9CAT response")
                return pd.DataFrame(
                    columns=["Player", "Status", "Return_Date", "Comment"]
                )

            df = pd.DataFrame(injury_data)
            logger.info(f"Fetched injury data for {len(df)} players from 9CAT")
            return df

        except DataFetchError:
            raise
        except Exception as e:
            raise DataFetchError(f"Failed to fetch 9CAT injury data: {e}")

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _fetch_player_id_map(self) -> dict[str, str]:
        """
        Fetch the players endpoint and return a mapping of player_id → player_name.

        Returns:
            {player_id_str: player_name}
        """
        params = {"competitions": 103, "lang": 1}
        data = self.fetch_json(self.settings.NINECAT_API_URL, params=params)

        players_dict: dict[str, Any] = data.get("103", {}).get("players", {})

        if not players_dict:
            logger.warning(
                "No players found in 9CAT players response — name mapping will be empty"
            )
            return {}

        return {
            player_id: player_info.get("name", "Unknown")
            for player_id, player_info in players_dict.items()
            if isinstance(player_info, dict)
        }

    def _fetch_injuries(self, id_to_name: dict[str, str]) -> list[dict[str, str]]:
        """
        Fetch the injuries endpoint and enrich each record with the player name.

        Args:
            id_to_name: Mapping of player ID → canonical player name.

        Returns:
            List of injury dictionaries ready for DataFrame construction.
        """
        params = {"competitions": 103, "lang": 1}
        data = self.fetch_json(self.settings.NINECAT_INJURIES_URL, params=params)

        injury_records = []

        for player_id, injury_info in data.items():
            if not isinstance(injury_info, dict):
                continue

            player_name = id_to_name.get(str(player_id))
            if not player_name:
                logger.debug(f"No name found for player ID {player_id}, skipping")
                continue

            metadata: dict[str, Any] = injury_info.get("metadata", {})

            injury_records.append(
                {
                    "Player": player_name,
                    # Prefer the more granular metadata status; fall back to top-level
                    "Status": metadata.get("status") or injury_info.get("game", ""),
                    "Return_Date": metadata.get("xDate", ""),
                    "Comment": injury_info.get("comments", ""),
                }
            )

        return injury_records
