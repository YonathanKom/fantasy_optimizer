"""League-specific configuration presets."""

import os
from dataclasses import dataclass
from enum import Enum
from typing import ClassVar

from core.constants import ALL_CATEGORIES, BASE_POSITIONS, CATEGORY_DIRECTIONS


class LeagueType(str, Enum):
    """Supported league types."""
    DISCORD = "DISCORD"
    TELEGRAM = "TELEGRAM"
    YAHOO = "YAHOO"


@dataclass(frozen=True)
class LeagueConfig:
    """Configuration for a specific fantasy league."""
    
    # League identification
    name: LeagueType
    teams_file: str
    
    # Roster constraints
    active_roster_size: int = 13
    lineup_size: int = 10
    il_slots: int = 2
    max_removed_players: int = 3
    
    # Position configuration
    position_column: str = '9Cat_Pos'
    
    # Playoff configuration
    playoff_weeks: tuple[int, ...] = (19, 20, 21)
    after_trade_deadline: bool = False
    
    # Statistical categories (from constants)
    all_categories: ClassVar[tuple[str, ...]] = ALL_CATEGORIES
    category_directions: ClassVar[dict[str, int]] = CATEGORY_DIRECTIONS
    
    @property
    def is_yahoo_format(self) -> bool:
        """Check if this is a Yahoo format league."""
        return self.position_column == 'Yahoo_Pos'
    
    @property
    def league_mode(self) -> str:
        """Get league mode string for position calculations."""
        return 'YAHOO' if self.is_yahoo_format else '9CAT'
    
    @property
    def full_path(self) -> str:
        """Returns the full path: data/teams/<filename>"""
        return os.path.join('data', 'teams', self.teams_file)


# Predefined league configurations
DISCORD_CONFIG = LeagueConfig(
    name=LeagueType.DISCORD,
    teams_file='teams_discord.yaml',
    il_slots=2,
    position_column='9Cat_Pos',
    playoff_weeks=(19, 20, 21),
    after_trade_deadline=True
)

TELEGRAM_CONFIG = LeagueConfig(
    name=LeagueType.TELEGRAM,
    teams_file='teams_telegram.yaml',
    il_slots=2,
    position_column='9Cat_Pos',
    playoff_weeks=(21, 22, 23),
    after_trade_deadline=True
)

YAHOO_CONFIG = LeagueConfig(
    name=LeagueType.YAHOO,
    teams_file='teams_yahoo.yaml',
    il_slots=3,
    position_column='Yahoo_Pos',
    playoff_weeks=(21, 22, 23),
    after_trade_deadline=True
)

# Registry of all league configurations
LEAGUE_REGISTRY: dict[LeagueType, LeagueConfig] = {
    LeagueType.DISCORD: DISCORD_CONFIG,
    LeagueType.TELEGRAM: TELEGRAM_CONFIG,
    LeagueType.YAHOO: YAHOO_CONFIG,
}


def get_league_config(league_type: LeagueType | str) -> LeagueConfig:
    """
    Get league configuration by type.
    
    Args:
        league_type: League type enum or string
        
    Returns:
        League configuration
        
    Raises:
        ValueError: If league type is not recognized
    """
    if isinstance(league_type, str):
        try:
            league_type = LeagueType(league_type.upper())
        except ValueError:
            valid = ', '.join(lt.value for lt in LeagueType)
            raise ValueError(
                f"Invalid league type '{league_type}'. "
                f"Valid options: {valid}"
            )
    
    return LEAGUE_REGISTRY[league_type]


def get_league_slots(league_mode: str) -> dict[str, frozenset[str]]:
    """
    Get roster slot definitions for a league format.
    
    Args:
        league_mode: Either 'YAHOO' or '9CAT'
        
    Returns:
        Dictionary mapping slot names to eligible position sets
    """
    base_slots = {
        "PG": frozenset({"PG"}),
        "SG": frozenset({"SG"}),
        "SF": frozenset({"SF"}),
        "PF": frozenset({"PF"}),
        "G": frozenset({"PG", "SG"}),
        "F": frozenset({"SF", "PF"}),
    }
    
    if league_mode == 'YAHOO':
        yahoo_slots = {
            "C1": frozenset({"C"}),
            "C2": frozenset({"C"}),
            "U1": BASE_POSITIONS,
            "U2": BASE_POSITIONS,
        }
        return {**base_slots, **yahoo_slots}
    
    # 9CAT format
    ninecat_slots = {
        "C": frozenset({"C"}),
        "U1": BASE_POSITIONS,
        "U2": BASE_POSITIONS,
        "U3": BASE_POSITIONS,
    }
    return {**base_slots, **ninecat_slots}