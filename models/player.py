"""Player data models."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class PlayerStats:
    """Statistical projections for a player."""
    
    # Counting stats
    three_pm: float = 0.0
    pts: float = 0.0
    reb: float = 0.0
    ast: float = 0.0
    stl: float = 0.0
    blk: float = 0.0
    tov: float = 0.0
    
    # Shooting stats
    fgm: float = 0.0
    fga: float = 0.0
    ftm: float = 0.0
    fta: float = 0.0
    
    # Derived stats
    fg_pct: float = 0.0
    ft_pct: float = 0.0
    fg_impact: float = 0.0
    ft_impact: float = 0.0
    
    # Z-scores
    z_scores: dict[str, float] = field(default_factory=dict)
    
    @property
    def total_value(self) -> float:
        """Calculate total player value from z-scores."""
        return sum(self.z_scores.values())
    
    def to_dict(self) -> dict[str, float]:
        """Convert to dictionary for calculations."""
        return {
            '3PM': self.three_pm,
            'PTS': self.pts,
            'REB': self.reb,
            'AST': self.ast,
            'STL': self.stl,
            'BLK': self.blk,
            'TOV': self.tov,
            'FGM': self.fgm,
            'FGA': self.fga,
            'FTM': self.ftm,
            'FTA': self.fta,
            'FG%': self.fg_pct,
            'FT%': self.ft_pct,
            'FG_Impact': self.fg_impact,
            'FT_Impact': self.ft_impact,
        }


@dataclass
class Player:
    """Complete player information."""
    
    # Identity
    name: str
    normalized_name: str
    team: Optional[str] = None
    
    # Status
    injury_status: str = ""
    
    # Positions
    yahoo_pos: str = ""
    ninecat_pos: str = ""
    
    # Rankings
    yahoo_rank: Optional[int] = None
    ninecat_rank: Optional[int] = None
    value_rank: Optional[int] = None
    
    # Playing time
    games_played: float = 0.0
    minutes_per_game: float = 0.0
    games_until_end: float = 0.0
    
    # Statistics
    average_stats: PlayerStats = field(default_factory=PlayerStats)
    playoff_stats: PlayerStats = field(default_factory=PlayerStats)
    season_stats: PlayerStats = field(default_factory=PlayerStats)
    
    @property
    def is_injured(self) -> bool:
        """Check if player is currently injured."""
        return self.injury_status == "INJ"
    
    @property
    def positions(self) -> set[str]:
        """Get all eligible positions for this player."""
        pos_str = self.ninecat_pos or self.yahoo_pos or ""
        return {p.strip() for p in pos_str.split(',') if p.strip()}
    
    @property
    def player_value(self) -> float:
        """Get total player value."""
        return self.average_stats.total_value
    
    @property
    def season_value(self) -> float:
        """Get total player value."""
        return self.season_stats.total_value
    
    @property
    def playoff_value(self) -> float:
        """Get total player value."""
        return self.playoff_stats.total_value
    
    def __hash__(self) -> int:
        """Make player hashable by normalized name."""
        return hash(self.normalized_name)
    
    def __eq__(self, other: object) -> bool:
        """Players are equal if normalized names match."""
        if not isinstance(other, Player):
            return NotImplemented
        return self.normalized_name == other.normalized_name