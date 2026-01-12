"""Position eligibility analysis using Hall's Marriage Theorem - Updated for parallelization."""

from functools import lru_cache
from itertools import combinations
from typing import Iterable

from config.league_presets import LeagueConfig, get_league_slots
from models.player import Player
from utils.logging_config import get_logger

logger = get_logger(__name__)


class PositionAnalyzer:
    """
    Analyzes roster position eligibility using Hall's Marriage Theorem.
    
    Determines if a roster can fill all required lineup slots with
    eligible players by checking the Hall's Marriage condition.
    
    Note: Caching removed for thread-safety in parallel processing.
    Deficiencies are now pre-computed externally.
    """
    
    def __init__(self, league_config: LeagueConfig):
        """
        Initialize position analyzer.
        
        Args:
            league_config: League configuration with position rules
        """
        self.league_config = league_config
        self.slots = get_league_slots(league_config.league_mode)
        self.constraints = self._precompute_slot_constraints()
        
        logger.debug(
            f"Initialized PositionAnalyzer for {league_config.league_mode} "
            f"with {len(self.constraints)} constraints"
        )
    
    def _precompute_slot_constraints(self) -> list[tuple[int, frozenset[str]]]:
        """
        Precompute position constraints for Hall's condition checking.
        
        For efficiency, removes redundant constraints where one constraint
        dominates another (stricter positions + equal/higher needs).
        
        Returns:
            List of (needed_count, allowed_positions) tuples
        """
        slot_names = list(self.slots.keys())
        
        # Step 1: Group by allowed positions, keep max needed count
        constraints_by_positions: dict[frozenset[str], int] = {}
        
        for r in range(1, len(slot_names) + 1):
            for subset in combinations(slot_names, r):
                # Union of all positions allowed by this subset of slots
                allowed = frozenset().union(*(self.slots[s] for s in subset))
                
                # Keep maximum "needed" count for each unique position set
                if allowed not in constraints_by_positions or r > constraints_by_positions[allowed]:
                    constraints_by_positions[allowed] = r
        
        candidates = [
            (needed, allowed)
            for allowed, needed in constraints_by_positions.items()
        ]
        
        # Step 2: Remove dominated constraints
        final_constraints = []
        
        for i, (need_y, allow_y) in enumerate(candidates):
            is_dominated = False
            
            for j, (need_x, allow_x) in enumerate(candidates):
                if i == j:
                    continue
                
                # Constraint X dominates Y if:
                # - X has stricter positions (subset)
                # - X needs equal or more players
                if allow_x.issubset(allow_y) and need_x >= need_y:
                    is_dominated = True
                    break
            
            if not is_dominated:
                final_constraints.append((need_y, allow_y))
        
        logger.debug(
            f"Reduced {len(candidates)} candidates to "
            f"{len(final_constraints)} non-redundant constraints"
        )
        
        return final_constraints
    
    def calculate_deficiency(
        self,
        roster: Iterable[Player],
        lineup_size: int = 10
    ) -> int:
        """
        Calculate position deficiency for a specific lineup.
        
        This method computes the Hall's defect (minimum unfillable slots)
        for the given roster. No caching - use pre-computed maps instead.
        
        Args:
            roster: Players to analyze (should be the optimal lineup)
            lineup_size: Target lineup size (default 10)
            
        Returns:
            Deficiency score (0 = perfectly fillable lineup)
        """
        # Extract position sets from players
        roster_list = list(roster)
        position_sets = []
        
        for player in roster_list:
            position_set = player.positions
            if position_set:
                position_sets.append(frozenset(position_set))
        
        if not position_sets:
            logger.warning("No players with valid positions")
            return 0
        
        # Calculate deficiency using Hall's theorem
        return self._calculate_halls_defect(tuple(position_sets))
    
    def _calculate_halls_defect(
        self,
        lineup: tuple[frozenset[str], ...]
    ) -> int:
        """
        Calculate Hall's defect for a specific lineup.
        
        Hall's Defect = max(|Subset of Slots| - |Eligible Players|)
        over all possible slot subsets.
        
        This method is public so it can be called by DeficiencyPrecomputer.
        
        Args:
            lineup: Tuple of position sets for each player
            
        Returns:
            Maximum defect (0 = perfectly fillable)
        """
        max_defect = 0
        
        for needed_count, allowed_positions in self.constraints:
            # Count players eligible for ANY position in allowed_positions
            eligible_count = sum(
                1 for player_positions in lineup
                if not player_positions.isdisjoint(allowed_positions)
            )
            
            # Calculate shortage
            defect = needed_count - eligible_count
            
            if defect > max_defect:
                max_defect = defect
        
        return max_defect
    
    def is_roster_valid(
        self,
        roster: Iterable[Player],
        lineup_size: int = 10
    ) -> bool:
        """
        Check if roster can fill all positions (zero deficiency).
        
        Args:
            roster: Players to check
            lineup_size: Required lineup size
            
        Returns:
            True if roster can fill all positions
        """
        return self.calculate_deficiency(roster, lineup_size) == 0
    
    def get_constraints_info(self) -> dict[str, int]:
        """
        Get constraint information.
        
        Returns:
            Dictionary with constraint count
        """
        return {
            'num_constraints': len(self.constraints)
        }