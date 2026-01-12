"""Position eligibility analysis using Hall's Marriage Theorem with caching."""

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
    
    Includes caching for position deficiency calculations to improve
    performance when evaluating similar player combinations.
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
        
        # Cache for deficiency calculations
        self._deficiency_cache: dict[tuple[frozenset[str], ...], int] = {}
        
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
            Calculate total position deficiency summed over all possible lineups.
            
            This method computes the sum of Hall's defects across all possible
            combinations of lineup_size players from the roster. Results are cached
            for performance.
            
            Args:
                roster: Players to analyze
                lineup_size: Target lineup size (default 10)
                
            Returns:
                Total deficiency score summed across all combinations
            """
            roster_list = list(roster)
            
            # Create cache key from the full roster
            roster_position_sets = []
            for player in roster_list:
                position_set = player.positions
                if position_set:
                    roster_position_sets.append(frozenset(position_set))
            
            if not roster_position_sets:
                logger.warning("No players with valid positions")
                return 0
            
            # Cache key includes roster AND lineup_size
            cache_key = tuple(sorted(roster_position_sets))
            
            # Check cache first
            if cache_key in self._deficiency_cache:
                return self._deficiency_cache[cache_key]
            
            # Calculate sum of deficiencies over all combinations
            total_deficiency = 0
            num_combinations = 0
            
            # Generate all combinations of lineup_size players
            for combo_indices in combinations(range(len(roster_list)), lineup_size):
                # Extract position sets for this combination
                combo_position_sets = tuple(
                    roster_position_sets[i] for i in combo_indices 
                    if i < len(roster_position_sets)
                )
                
                if combo_position_sets:
                    # Calculate deficiency for this specific combination
                    deficiency = self._calculate_halls_defect(combo_position_sets)
                    total_deficiency += deficiency
                    num_combinations += 1
            
            # Cache the result
            self._deficiency_cache[cache_key] = total_deficiency
            
            logger.debug(
                f"Total deficiency: {total_deficiency} across {num_combinations} combinations "
                f"(cached: {len(self._deficiency_cache)} entries)"
            )
            
            return total_deficiency
    
    def _calculate_halls_defect(
        self,
        lineup: tuple[frozenset[str], ...]
    ) -> int:
        """
        Calculate Hall's defect for a specific lineup.
        
        Hall's Defect = max(|Subset of Slots| - |Eligible Players|)
        over all possible slot subsets.
        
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
    
    def clear_cache(self) -> None:
        """Clear the deficiency calculation cache."""
        cache_size = len(self._deficiency_cache)
        self._deficiency_cache.clear()
        logger.debug(f"Cleared deficiency cache ({cache_size} entries)")
    
    def get_cache_stats(self) -> dict[str, int]:
        """
        Get cache statistics.
        
        Returns:
            Dictionary with cache size and other stats
        """
        return {
            'cache_size': len(self._deficiency_cache),
            'num_constraints': len(self.constraints)
        }