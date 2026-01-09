"""Roster management and stat aggregation."""

from itertools import combinations
from typing import Iterable, Optional, Any

from models.player import Player
from models.roster import Roster
from utils.logging_config import get_logger

logger = get_logger(__name__)


class RosterManager:
    """Handles roster processing and statistical calculations."""
    
    def __init__(self, active_roster_size: int = 13):
        """
        Initialize roster manager.
        
        Args:
            active_roster_size: Maximum active roster spots
        """
        self.active_roster_size = active_roster_size
    
    def process_roster(
        self,
        player_names: list[str],
        player_lookup: dict[str, Player],
        il_slots: int,
        owner: str = "User"
    ) -> Roster:
        """
        Process roster, separating healthy and injured players.
        
        Injured players beyond IL capacity are moved to active roster.
        IL assignment prioritizes highest-value injured players.
        
        Args:
            player_names: List of player names
            player_lookup: Mapping of normalized names to Player objects
            il_slots: Number of IL slots available
            owner: Owner name for the roster
            
        Returns:
            Processed Roster object
        """
        if not player_names:
            return Roster(owner=owner)
        
        healthy: list[Player] = []
        injured: list[Player] = []
        
        # Separate healthy and injured
        for name in player_names:
            normalized = name.lower().strip()
            player = player_lookup.get(normalized)
            
            if not player:
                logger.warning(f"Player not found in lookup: {name}")
                continue
            
            if player.is_injured:
                injured.append(player)
            else:
                healthy.append(player)
        
        # Sort injured by value (best players get IL priority)
        injured.sort(key=lambda p: p.player_value, reverse=True)
        
        # Split injured players
        il_players = injured[:il_slots]
        overflow_injured = injured[il_slots:]
        
        # Overflow injured must be active
        active_players = healthy + overflow_injured
        
        logger.info(
            f"Processed roster for {owner}: "
            f"{len(active_players)} active, {len(il_players)} IL"
        )
        
        return Roster(
            owner=owner,
            active_players=active_players,
            il_players=il_players
        )
    
    def get_optimal_lineup_stats(
        self,
        players: Iterable[Player],
        limit_to_active: bool = True,
        use_playoff: bool = True,
        opponent_stats_list: Optional[list[dict[str, float]]] = None,
        scaling: dict[str, float] = {},
        stat_analyzer: Optional[Any] = None
    ) -> tuple[dict[str, float], list[Player]]:
        """
        Calculate stats for optimal lineup.
        
        For opponents (when opponent_stats_list is None):
            Simply takes top N players by player_value
        
        For your team (when opponent_stats_list is provided):
            Finds the exact combination of active_roster_size players
            that maximizes average win probability against opponents
        
        Args:
            players: Available players
            limit_to_active: If True, limit to active_roster_size
            use_playoff: Whether to use playoff or season stats
            opponent_stats_list: List of opponent stat dicts (for optimization)
            scaling: League context scaling factors (for optimization)
            stat_analyzer: StatisticalAnalyzer instance (for optimization)
            
        Returns:
            Tuple of (aggregated_stats_dict, players_used)
        """
        player_list = list(players)
        
        # If not limiting or if opponent optimization not requested, use simple approach
        if not limit_to_active or opponent_stats_list is None:
            # Sort by value and take top N
            player_list.sort(key=lambda p: p.playoff_value if use_playoff else p.season_value, reverse=True)
            
            if limit_to_active and len(player_list) > self.active_roster_size:
                player_list = player_list[:self.active_roster_size]
            
            stats = self.aggregate_stats(player_list, use_playoff)
            logger.debug(f"Calculated stats for {len(player_list)} players (simple)")
            
            return stats, player_list
        
        # Optimize lineup for maximum win probability
        if len(player_list) <= self.active_roster_size:
            # No choice to make
            stats = self.aggregate_stats(player_list, use_playoff)
            logger.debug(f"All {len(player_list)} players used (no optimization needed)")
            return stats, player_list
                
        optimal_lineup = self._optimize_lineup_exhaustive(
            player_list,
            opponent_stats_list,
            scaling,
            stat_analyzer,
            use_playoff
        )
        
        stats = self.aggregate_stats(optimal_lineup, use_playoff)
        
        return stats, optimal_lineup
    
    def _optimize_lineup_exhaustive(
        self,
        players: list[Player],
        opponent_stats_list: list[dict[str, float]],
        scaling: dict[str, float],
        stat_analyzer: Any,
        use_playoff: bool
    ) -> list[Player]:
        """
        Find optimal lineup by locking the best half and exhaustively 
        checking combinations for the remaining spots.
        
        Args:
            players: Available players
            opponent_stats_list: Opponent stat dictionaries
            scaling: League context scaling
            stat_analyzer: StatisticalAnalyzer instance
            use_playoff: Whether to use playoff stats for sorting and aggregation
            
        Returns:
            List of players in optimal lineup
        """
        best_prob = -1.0
        best_lineup = []
        
        # 1. Sort players based on the requested metric
        # We sort in descending order (reverse=True) so the "best" players are at index 0
        sort_key = lambda x: x.playoff_value if use_playoff else x.season_value
        players.sort(key=sort_key, reverse=True)
        
        # 2. Determine how many players to lock
        locked_count = (self.active_roster_size + 1) // 2
        
        # 3. Split the roster into locked (best) and pool (worst)
        locked_players = players[:locked_count]
        remaining_pool = players[locked_count:]
        
        # Calculate how many spots are left to fill
        spots_needed = self.active_roster_size - len(locked_players)
        
        # 4. Iterate only through combinations of the remaining pool
        for combo in combinations(remaining_pool, spots_needed):
            
            # Combine the fixed best players with the current combination of the rest
            lineup = locked_players + list(combo)
            stats = self.aggregate_stats(lineup, use_playoff)
            
            avg_prob = stat_analyzer.calculate_average_win_probability(
                stats,
                opponent_stats_list,
                scaling
            )
            
            if avg_prob > best_prob:
                best_prob = avg_prob
                best_lineup = lineup
        
        logger.debug(f"Best win probability: {best_prob:.4f}")
        return best_lineup
    
    def _optimize_lineup_heuristic(
        self,
        players: list[Player],
        opponent_stats_list: list[dict[str, float]],
        scaling: dict[str, float],
        stat_analyzer: Any,
        use_playoff: bool
    ) -> list[Player]:
        """
        Find optimal lineup using greedy heuristic with local search.
        
        Strategy:
        1. Start with top N players by value
        2. Iteratively try swapping each player with bench players
        3. Keep swap if it improves win probability
        4. Repeat until no improvement
        
        Args:
            players: Available players
            opponent_stats_list: Opponent stat dictionaries
            scaling: League context scaling
            stat_analyzer: StatisticalAnalyzer instance
            use_playoff: Whether to use playoff stats
            
        Returns:
            List of players in optimal lineup
        """
        # Start with greedy solution
        sorted_players = sorted(players, key=lambda p: p.player_value, reverse=True)
        current_lineup = sorted_players[:self.active_roster_size]
        bench = sorted_players[self.active_roster_size:]
        
        current_stats = self.aggregate_stats(current_lineup, use_playoff)
        current_prob = stat_analyzer.calculate_average_win_probability(
            current_stats,
            opponent_stats_list,
            scaling
        )
        
        logger.info(f"Starting heuristic with win prob: {current_prob:.4f}")
        
        improved = True
        iteration = 0
        
        while improved:
            improved = False
            iteration += 1
            logger.debug(f"Heuristic iteration {iteration}")
            
            # Try swapping each lineup player with each bench player
            for i, lineup_player in enumerate(current_lineup):
                for bench_player in bench:
                    # Create test lineup
                    test_lineup = current_lineup.copy()
                    test_lineup[i] = bench_player
                    
                    # Calculate win probability
                    test_stats = self.aggregate_stats(test_lineup, use_playoff)
                    test_prob = stat_analyzer.calculate_average_win_probability(
                        test_stats,
                        opponent_stats_list,
                        scaling
                    )
                    
                    # If improvement found, make the swap
                    if test_prob > current_prob:
                        logger.debug(
                            f"Swap improved: {lineup_player.name} -> {bench_player.name} "
                            f"({current_prob:.4f} -> {test_prob:.4f})"
                        )
                        current_lineup[i] = bench_player
                        bench.remove(bench_player)
                        bench.append(lineup_player)
                        current_prob = test_prob
                        current_stats = test_stats
                        improved = True
                        break
                
                if improved:
                    break
        
        logger.info(f"Heuristic converged after {iteration} iterations: {current_prob:.4f}")
        return current_lineup
    
    def aggregate_stats(self, players: Iterable[Player], use_playoff: bool = True) -> dict[str, float]:
        """
        Aggregate statistics for a collection of players.
        
        Args:
            players: Players to aggregate
            use_playoff: Whether to use playoff or season stats
            
        Returns:
            Dictionary with summed stats and calculated percentages
        """
        totals = {
            'FGM': 0.0,
            'FGA': 0.0,
            'FTM': 0.0,
            'FTA': 0.0,
            '3PM': 0.0,
            'PTS': 0.0,
            'REB': 0.0,
            'AST': 0.0,
            'STL': 0.0,
            'BLK': 0.0,
            'TOV': 0.0
        }
        
        for player in players:
            if use_playoff:
                stats_dict = player.playoff_stats.to_dict()
            else:
                stats_dict = player.season_stats.to_dict()
            for key in totals:
                totals[key] += stats_dict.get(key, 0.0)
        
        # Calculate shooting percentages
        totals['FG%'] = totals['FGM'] / totals['FGA'] if totals['FGA'] > 0 else 0.0
        totals['FT%'] = totals['FTM'] / totals['FTA'] if totals['FTA'] > 0 else 0.0
        
        return totals
    
    def identify_forced_active_injured(
        self,
        active_players: Iterable[Player]
    ) -> list[Player]:
        """
        Identify injured players forced to be active (IL overflow).
        
        Args:
            active_players: Players in active roster
            
        Returns:
            List of injured players on active roster
        """
        forced_injured = [p for p in active_players if p.is_injured]
        
        if forced_injured:
            logger.warning(
                f"Found {len(forced_injured)} injured players on active roster"
            )
        
        return forced_injured
    
    def get_tradeable_players(
        self,
        rosters: dict[str, Roster],
        ignored_teams: set[str],
        min_games_threshold: float = 0.0
    ) -> list[tuple[Player, str]]:
        """
        Build pool of tradeable players from opponents.
        
        Filters out injured players and players from ignored teams.
        
        Args:
            rosters: Dictionary of {owner: Roster}
            ignored_teams: Set of team owners to exclude
            min_games_threshold: Minimum GP threshold
            
        Returns:
            List of (Player, owner_name) tuples
        """
        tradeable: list[tuple[Player, str]] = []
        
        for owner, roster in rosters.items():
            # Skip ignored teams
            if owner in ignored_teams:
                continue
            
            for player in roster.active_players:
                # Skip injured players
                if player.is_injured:
                    continue
                
                # Skip players below GP threshold
                if player.games_played < player.games_until_end * 65 / 82:
                    continue
                
                tradeable.append((player, owner))
        
        logger.info(f"Found {len(tradeable)} tradeable players")
        
        return tradeable