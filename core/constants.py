"""Application-wide constants."""

import os
from enum import Enum
from typing import Final


class MpgSource(str, Enum):
    """Source for minutes-per-game projections."""

    FANTASYPROS = "fantasypros"
    DARKO = "darko"


# Basketball positions
BASE_POSITIONS: Final[frozenset[str]] = frozenset({"PG", "SG", "SF", "PF", "C"})

# Statistical categories
COUNTING_STATS: Final[tuple[str, ...]] = (
    "3PM",
    "PTS",
    "REB",
    "AST",
    "STL",
    "BLK",
    "TOV",
)

PERCENTAGE_STATS: Final[tuple[str, ...]] = ("FG%", "FT%")

ALL_CATEGORIES: Final[tuple[str, ...]] = COUNTING_STATS + PERCENTAGE_STATS

# Category directions (1 = higher is better, -1 = lower is better)
CATEGORY_DIRECTIONS: Final[dict[str, int]] = {
    "FG_Impact": 1,
    "FT_Impact": 1,
    "3PM": 1,
    "PTS": 1,
    "REB": 1,
    "AST": 1,
    "STL": 1,
    "BLK": 1,
    "TOV": -1,
}


# Base data directory
DATA_DIR: Final[str] = "data"

# File names
ALIAS_FILE: Final[str] = os.path.join(DATA_DIR, "player_aliases.json")
IGNORED_MATCHES_FILE: Final[str] = os.path.join(DATA_DIR, "player_ignored_matches.json")
YAHOO_FILE: Final[str] = os.path.join(DATA_DIR, "yahoo_fantasy_players.csv")
# SCHEDULE_FILE: Final[str] = os.path.join(DATA_DIR, "nba_schedule.csv")
SCHEDULE_FILE: Final[str] = (
    r"C:\Users\jonat\Documents\VSCode Projects\fantasy_optimizer_2\data\schedule.csv"
)
# OUTPUT_FILE: Final[str] = os.path.join(DATA_DIR, "DARKO_Hybrid_Projections_Totals.csv")
OUTPUT_FILE: Final[str] = (
    r"C:\Users\jonat\Documents\VSCode Projects\fantasy_optimizer_2\data\projections.csv"
)
MATCHUP_REPORT_FILE: Final[str] = os.path.join(DATA_DIR, "matchups_detailed.txt")

# HTTP Headers
DEFAULT_USER_AGENT: Final[str] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
