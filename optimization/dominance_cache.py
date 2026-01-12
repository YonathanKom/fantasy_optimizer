"""Player dominance cache for optimization speedup."""

import numpy as np
from typing import Optional

from models.player import Player
from utils.logging_config import get_logger

logger = get_logger(__name__)


class PlayerDominanceCache:
    """
    Cache for tracking player dominance relationships to avoid redundant evaluations.
    
    A player A dominates player B if A has better or equal stats in all categories.
    If we've determined that swapping player X doesn't improve the roster,
    then any player dominated by X also won't improve the roster.
    """
    
    def __init__(self, use_playoff: bool = True):
        """
        Initialize the dominance cache.
        
        Args:
            use_playoff: Whether to use playoff stats for dominance comparison
        """
        self.use_playoff = use_playoff
        self.failed_players: set[str] = set()
        self.dominance_map: dict[str, set[str]] = {}
        self.stat_vectors: dict[str, np.ndarray] = {}
    
    def _get_stat_vector(self, player: Player) -> Optional[np.ndarray]:
        """
        Get comparable stat vector for a player.
        
        Args:
            player: Player to get stats for
            
        Returns:
            Numpy array of relevant stats, or None if unavailable
        """
        # Check cache first
        if player.name in self.stat_vectors:
            return self.stat_vectors[player.name]
        
        stats = player.playoff_stats if self.use_playoff else player.season_stats
        if not stats:
            return None
        
        # Use z-scores if available (most accurate comparison)
        z_scores = stats.z_scores
        if z_scores:
            vec = np.array([
                z_scores.get('PTS', 0),
                z_scores.get('REB', 0),
                z_scores.get('AST', 0),
                z_scores.get('STL', 0),
                z_scores.get('BLK', 0),
                z_scores.get('3PM', 0),
                z_scores.get('FG_Impact', 0),
                z_scores.get('FT_Impact', 0),
                -z_scores.get('TOV', 0)  # Negative because lower is better
            ], dtype=np.float32)
        else:
            # Fallback to raw stats
            vec = np.array([
                stats.pts,
                stats.reb,
                stats.ast,
                stats.stl,
                stats.blk,
                stats.three_pm,
                stats.fg_impact,
                stats.ft_impact,
                -stats.tov  # Negative because lower is better
            ], dtype=np.float32)
        
        # Cache it
        self.stat_vectors[player.name] = vec
        return vec
    
    def is_dominated_by(self, player_a: Player, player_b: Player) -> bool:
        """
        Check if player_a is dominated by player_b (all stats worse or equal).
        
        A player is dominated when another player has better or equal performance
        in ALL statistical categories. This is a conservative check - we only
        skip a player if they're clearly worse across the board.
        
        Args:
            player_a: Player to check if dominated
            player_b: Potential dominating player
            
        Returns:
            True if player_a is dominated by player_b
        """
        vec_a = self._get_stat_vector(player_a)
        vec_b = self._get_stat_vector(player_b)
        
        if vec_a is None or vec_b is None:
            return False
        
        # Vectorized comparison
        # All stats in B >= stats in A, and at least one strictly >
        all_greater_equal = np.all(vec_b >= vec_a)
        at_least_one_greater = np.any(vec_b > vec_a)
        
        return all_greater_equal and at_least_one_greater
    
    def build_dominance_map(self, players: list[Player]) -> None:
        """
        Precompute dominance relationships for a set of players using vectorization.
        
        Args:
            players: List of players to analyze
        """
        logger.debug(f"Building dominance map for {len(players)} players...")
        
        # Pre-compute all stat vectors
        player_names = []
        stat_matrix = []
        
        for player in players:
            vec = self._get_stat_vector(player)
            if vec is not None:
                player_names.append(player.name)
                stat_matrix.append(vec)
        
        if not stat_matrix:
            logger.debug("No valid stat vectors found")
            return
        
        # Convert to numpy array for vectorized operations
        stat_matrix = np.array(stat_matrix)  # Shape: (n_players, n_stats)
        n_players = len(player_names)
        
        # Vectorized dominance checking
        # For each player i, check which players dominate it
        for i in range(n_players):
            dominated_by = set()
            vec_i = stat_matrix[i]
            
            # Broadcast comparison: compare vec_i with all other vectors
            greater_equal = stat_matrix >= vec_i  # Shape: (n_players, n_stats)
            strictly_greater = stat_matrix > vec_i
            
            # A player j dominates i if all stats >= and at least one >
            all_ge = np.all(greater_equal, axis=1)  # Shape: (n_players,)
            any_gt = np.any(strictly_greater, axis=1)  # Shape: (n_players,)
            
            dominates = all_ge & any_gt
            
            # Add all dominating players (except self)
            for j in range(n_players):
                if i != j and dominates[j]:
                    dominated_by.add(player_names[j])
            
            if dominated_by:
                self.dominance_map[player_names[i]] = dominated_by
        
        total_dominated = sum(len(v) for v in self.dominance_map.values())
        logger.debug(f"Dominance map built: {len(self.dominance_map)} players have dominators, "
                    f"{total_dominated} total dominance relationships")
    
    def mark_failed(self, player: Player) -> None:
        """
        Mark a player as failed (didn't improve roster).
        
        Args:
            player: Player that failed to improve roster
        """
        self.failed_players.add(player.name)
    
    def should_skip(self, player: Player) -> bool:
        """
        Determine if a player should be skipped based on dominance.
        
        A player should be skipped if:
        1. They've already been tested and failed, OR
        2. They're dominated by any player that has failed
        
        Args:
            player: Player to check
            
        Returns:
            True if player should be skipped
        """
        # Already tested and failed
        if player.name in self.failed_players:
            return True
        
        # Check if dominated by any failed player
        if player.name in self.dominance_map:
            dominated_by = self.dominance_map[player.name]
            if dominated_by & self.failed_players:
                return True
        
        return False
    
    def reset(self) -> None:
        """Reset the failed players cache for a new evaluation context."""
        self.failed_players.clear()
    
    def clear_all(self) -> None:
        """Clear all caches including dominance map and stat vectors."""
        self.failed_players.clear()
        self.dominance_map.clear()
        self.stat_vectors.clear()