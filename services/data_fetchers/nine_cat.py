"""9CAT API player data fetcher."""

from typing import Any

import pandas as pd

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class NineCatAPIFetcher(DataFrameFetcher):
    """Fetches player position data from 9CAT API."""

    def __init__(self, settings: AppSettings):
        """
        Initialize 9CAT fetcher.

        Args:
            settings: Application settings
        """
        super().__init__(settings)

    def fetch(self) -> pd.DataFrame:
        """
        Fetch player positions from 9CAT API.

        Returns:
            DataFrame with columns: Name, 9Cat_Pos, 9Cat_Rank

        Raises:
            DataFetchError: If fetching fails
        """
        logger.info("Fetching player data from 9CAT API...")

        params = {
            # "limit": 5000,
            # "season": self.CURRENT_SEASON
            "competitions": 103,
            "lang": 1,
        }

        try:
            data = self.fetch_json(self.settings.NINECAT_API_URL, params=params)

            players_dict = data.get("103", {}).get("players", {})

            if not players_dict:
                logger.warning("No players found in 9CAT response")
                return pd.DataFrame(columns=["Name", "9Cat_Pos", "9Cat_Rank"])

            player_data = self._extract_player_data(players_dict)
            df = pd.DataFrame(player_data)

            logger.info(f"Fetched data for {len(df)} players from 9CAT")
            return df

        except DataFetchError:
            raise
        except Exception as e:
            raise DataFetchError(f"Failed to fetch 9CAT data: {e}")

    def _extract_player_data(
        self, players_dict: dict[str, Any]
    ) -> list[dict[str, str | int]]:
        """
        Extract relevant player information from API response.

        Args:
            players_dict: Dictionary of player data from API

        Returns:
            List of player dictionaries
        """
        player_data = []

        for player_info in players_dict.values():
            if not isinstance(player_info, dict):
                continue

            pos_map = {18: "PG", 19: "SG", 20: "SF", 21: "PF", 22: "C"}
            pos_nums = player_info.get("positions", [])
            positions = ", ".join(
                pos_map[num] for num in pos_nums if num in pos_map.keys()
            )

            player_entry = {
                "Name": player_info.get("name", "Unknown"),
                "9Cat_Pos": positions,
                "9Cat_Rank": player_info.get("rank", {}).get("current", float("-inf")),
            }

            player_data.append(player_entry)

        return player_data
