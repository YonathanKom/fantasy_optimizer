"""Roster data models."""

from dataclasses import dataclass, field
from typing import Optional

from models.player import Player


@dataclass
class Roster:
    """Team roster with active and IL players."""
    
    owner: str
    active_players: list[Player] = field(default_factory=list)
    il_players: list[Player] = field(default_factory=list)
    
    @property
    def all_players(self) -> list[Player]:
        """Get all players on roster."""
        return self.active_players + self.il_players
    
    @property
    def active_count(self) -> int:
        """Count of active players."""
        return len(self.active_players)
    
    @property
    def il_count(self) -> int:
        """Count of IL players."""
        return len(self.il_players)
    
    @property
    def total_count(self) -> int:
        """Total roster size."""
        return self.active_count + self.il_count
    
    def get_player(self, name: str) -> Optional[Player]:
        """
        Find a player by name (case-insensitive).
        
        Args:
            name: Player name to search for
            
        Returns:
            Player if found, None otherwise
        """
        normalized = name.lower().strip()
        for player in self.all_players:
            if player.normalized_name == normalized:
                return player
        return None
    
    def has_player(self, name: str) -> bool:
        """Check if roster contains a player."""
        return self.get_player(name) is not None


@dataclass
class TradeProposal:
    """Represents a trade proposal."""
    
    giving: list[Player]
    receiving: list[Player]
    partner: str
    
    @property
    def net_players(self) -> int:
        """Calculate net change in roster size."""
        return len(self.receiving) - len(self.giving)
    
    def __str__(self) -> str:
        """String representation of trade."""
        give_names = ', '.join(p.name for p in self.giving)
        receive_names = ', '.join(p.name for p in self.receiving)
        return f"Trade with {self.partner}: Give [{give_names}] -> Get [{receive_names}]"


@dataclass
class WaiverMove:
    """Represents a waiver wire move."""
    
    dropping: Optional[Player]
    adding: Player
    
    @property
    def is_pure_add(self) -> bool:
        """Check if this is an add without dropping."""
        return self.dropping is None
    
    def __str__(self) -> str:
        """String representation of waiver move."""
        if self.is_pure_add:
            return f"Add {self.adding.name}"
        
        dropping = self.dropping
        assert dropping is not None
        return f"Drop {dropping.name} -> Add {self.adding.name}"