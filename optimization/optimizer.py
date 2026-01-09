"""Fantasy basketball roster optimization - OPTIMIZED IMPLEMENTATION."""

from functools import lru_cache
from typing import Any

from config.league_presets import LeagueConfig
from models.player import Player
from models.roster import Roster
from optimization.position_analyzer import PositionAnalyzer
from optimization.roster_manager import RosterManager
from services.statistical_analyzer import StatisticalAnalyzer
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
        
    def _get_stat_vector(self, player: Player) -> tuple[float, ...] | None:
        """
        Get comparable stat vector for a player.
        
        Args:
            player: Player to get stats for
            
        Returns:
            Tuple of relevant stats for comparison, or None if stats unavailable
        """
        stats = player.playoff_stats if self.use_playoff else player.season_stats
        if not stats:
            return None
        
        # Use z-scores if available (most accurate comparison)
        z_scores = stats.z_scores
        if z_scores:
            # Z-scores are already normalized and account for league context
            return (
                z_scores.get('PTS', 0),
                z_scores.get('REB', 0),
                z_scores.get('AST', 0),
                z_scores.get('STL', 0),
                z_scores.get('BLK', 0),
                z_scores.get('3PM', 0),
                z_scores.get('FG_Impact', 0),
                z_scores.get('FT_Impact', 0),
                -z_scores.get('TOV', 0)  # Negative because lower is better
            )
        
        # Fallback to raw stats if z-scores unavailable
        return (
            stats.pts,
            stats.reb,
            stats.ast,
            stats.stl,
            stats.blk,
            stats.three_pm,
            stats.fg_impact,
            stats.ft_impact,
            -stats.tov  # Negative because lower is better
        )
    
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
        stats_a = self._get_stat_vector(player_a)
        stats_b = self._get_stat_vector(player_b)
        
        if stats_a is None or stats_b is None:
            return False
        
        # Check if all stats in B are >= stats in A (and at least one is strictly >)
        all_greater_equal = all(b >= a for a, b in zip(stats_a, stats_b))
        at_least_one_greater = any(b > a for a, b in zip(stats_a, stats_b))
        
        return all_greater_equal and at_least_one_greater
    
    def build_dominance_map(self, players: list[Player]) -> None:
        """
        Precompute dominance relationships for a set of players.
        
        Args:
            players: List of players to analyze
        """
        logger.debug(f"Building dominance map for {len(players)} players...")
        
        for i, player in enumerate(players):
            dominated_by = set()
            
            for other in players:
                if player.name != other.name and self.is_dominated_by(player, other):
                    dominated_by.add(other.name)
            
            if dominated_by:
                self.dominance_map[player.name] = dominated_by
        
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
        """Reset the cache for a new evaluation context."""
        self.failed_players.clear()


class FantasyOptimizer:
    """
    Main optimizer for fantasy basketball roster decisions.
    
    Evaluates potential moves including:
    - Pure adds (when roster is under limit)
    - Pure drops (when roster is over limit)
    - Waiver swaps (drop + add)
    - Trade proposals
    
    Uses position eligibility analysis, statistical modeling, and
    win probability calculations to recommend optimal moves.
    Prioritizes playoff stats, then season stats as tiebreaker.
    """
    
    def __init__(self, league_config: LeagueConfig):
        """
        Initialize optimizer with league configuration.
        
        Args:
            league_config: League-specific settings
        """
        self.config = league_config
        self.position_analyzer = PositionAnalyzer(league_config)
        self.roster_manager = RosterManager(league_config.active_roster_size)
        self.stat_analyzer = StatisticalAnalyzer(league_config.active_roster_size)
        
        logger.info(f"Initialized FantasyOptimizer for {league_config.name.value} league")
    
    def optimize(
        self,
        my_roster: Roster,
        opponents: dict[str, Roster],
        free_agents: list[Player],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool = True,
        **kwargs: Any
    ) -> list[dict[str, Any]]:
        """
        Find optimal roster moves to maximize win probability.
        
        Args:
            my_roster: Your current roster
            opponents: Dictionary of opponent rosters
            free_agents: Available players on waivers
            playoff_scaling: Statistical scaling factors for playoffs
            season_scaling: Statistical scaling factors for season
            include_il_players: Whether to consider IL players in evaluations
            **kwargs: Additional parameters (ignored_teams, offered_trades, etc.)
            
        Returns:
            List of move dictionaries sorted by:
            1. Playoff win probability diff (primary)
            2. Season win probability diff (secondary)
        """
        logger.info("=" * 60)
        logger.info("Starting roster optimization")
        logger.info(f"Include IL players: {include_il_players}")
        logger.info("=" * 60)
        
        # Get opponent stats (for optimization)
        opp_playoff_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, limit_to_active=True, use_playoff=True
            )[0]
            for opp in opponents.values()
        ]
        
        opp_season_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, limit_to_active=True, use_playoff=False
            )[0]
            for opp in opponents.values()
        ]
        
        # Calculate baseline metrics with optimal lineup
        baseline_result = self._calculate_baseline_metrics(
            my_roster, opp_playoff_stats, opp_season_stats,
            playoff_scaling, season_scaling
        )
        
        logger.info(f"Baseline playoff deficiency: {baseline_result['playoff_deficiency']}")
        logger.info(f"Baseline season deficiency: {baseline_result['season_deficiency']}")
        logger.info(f"Current playoff win probability: {baseline_result['playoff_prob']:.2%}")
        logger.info(f"Current season win probability: {baseline_result['season_prob']:.2%}")
        
        # Determine which players to consider for moves
        eligible_players = self._get_eligible_players(my_roster, include_il_players)
        
        # Determine optimization mode
        roster_size = my_roster.active_count
        target_size = self.config.active_roster_size
        
        moves: list[dict[str, Any]] = []
        
        if roster_size < target_size:
            logger.info(f"Mode: ADD ({target_size - roster_size} spots available)")
            moves = self._evaluate_add_moves(
                my_roster, free_agents, baseline_result,
                opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling,
                include_il_players
            )
        
        elif roster_size > target_size:
            logger.info(f"Mode: DROP ({roster_size - target_size} players over)")
            moves = self._evaluate_drop_moves(
                my_roster, baseline_result,
                opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling,
                include_il_players
            )
        
        else:
            logger.info("Mode: SWAP/TRADE")
            moves = self._evaluate_swaps_and_trades(
                my_roster, free_agents, opponents,
                baseline_result, playoff_scaling, season_scaling,
                include_il_players, **kwargs
            )
        
        # Sort by playoff diff first, then season diff
        moves.sort(key=lambda x: (x.get('Playoff_Diff', 0), x.get('Season_Diff', 0)))
        
        logger.info(f"Found {len(moves)} potential moves")
        logger.info("=" * 60)
        
        return moves
    
    def _get_eligible_players(
        self,
        roster: Roster,
        include_il_players: bool
    ) -> list[Player]:
        """
        Get list of players eligible for roster moves.
        
        Args:
            roster: Current roster
            include_il_players: Whether to include IL players
            
        Returns:
            List of eligible players (active only or active + IL)
        """
        if include_il_players:
            return roster.all_players
        return roster.active_players
    
    def _create_proposed_roster(
        self,
        roster: Roster,
        players_to_add: list[Player] | None = None,
        players_to_remove: list[Player] | None = None,
        include_il_players: bool = True
    ) -> Roster:
        """
        Create a proposed roster after applying changes.
        
        Args:
            roster: Original roster
            players_to_add: Players to add to roster
            players_to_remove: Players to remove from roster
            include_il_players: Whether changes affect IL players too
            
        Returns:
            New roster with proposed changes
        """
        players_to_add = players_to_add or []
        players_to_remove = players_to_remove or []
        
        # Get base player list
        if include_il_players:
            base_players = roster.all_players
        else:
            base_players = roster.active_players
        
        # Apply removals
        new_players = [p for p in base_players if p not in players_to_remove]
        
        # Apply additions
        new_players.extend(players_to_add)
        
        # Construct new roster (maintaining IL separation if not including IL)
        if include_il_players:
            return Roster(
                owner=roster.owner,
                active_players=new_players,
                il_players=[]
            )
        else:
            return Roster(
                owner=roster.owner,
                active_players=new_players,
                il_players=roster.il_players
            )
    
    def _calculate_baseline_metrics(
        self,
        my_roster: Roster,
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float]
    ) -> dict[str, Any]:
        """
        Calculate baseline metrics including optimal lineup and deficiency.
        
        Args:
            my_roster: Current roster
            opp_playoff_stats: Opponent playoff statistics
            opp_season_stats: Opponent season statistics
            playoff_scaling: Playoff scaling factors
            season_scaling: Season scaling factors
            
        Returns:
            Dictionary with playoff/season probabilities and deficiencies
        """
        # Get optimal playoff lineup and stats
        playoff_stats, playoff_lineup = self.roster_manager.get_optimal_lineup_stats(
            my_roster.all_players,
            limit_to_active=True,
            use_playoff=True,
            opponent_stats_list=opp_playoff_stats,
            scaling=playoff_scaling,
            stat_analyzer=self.stat_analyzer
        )
        
        # Calculate playoff win probability
        playoff_prob = self.stat_analyzer.calculate_average_win_probability(
            playoff_stats, opp_playoff_stats, playoff_scaling
        )
        
        # Calculate deficiency on optimal playoff lineup
        playoff_deficiency = self.position_analyzer.calculate_deficiency(
            playoff_lineup, lineup_size=10
        )
        
        # Get optimal season lineup and stats
        season_stats, season_lineup = self.roster_manager.get_optimal_lineup_stats(
            my_roster.all_players,
            limit_to_active=True,
            use_playoff=False,
            opponent_stats_list=opp_season_stats,
            scaling=season_scaling,
            stat_analyzer=self.stat_analyzer
        )
        
        # Calculate season win probability
        season_prob = self.stat_analyzer.calculate_average_win_probability(
            season_stats, opp_season_stats, season_scaling
        )
        
        # Calculate deficiency on optimal season lineup
        season_deficiency = self.position_analyzer.calculate_deficiency(
            season_lineup, lineup_size=10
        )
        
        return {
            'playoff_prob': playoff_prob,
            'season_prob': season_prob,
            'playoff_deficiency': playoff_deficiency,
            'season_deficiency': season_deficiency,
            'playoff_lineup': playoff_lineup,
            'season_lineup': season_lineup
        }
    
    def _calculate_proposed_metrics(
        self,
        proposed_roster: Roster,
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        skip_season: bool = False
    ) -> dict[str, Any]:
        """
        Calculate metrics for a proposed roster change.
        
        Args:
            proposed_roster: The proposed roster after changes
            opp_playoff_stats: Opponent playoff statistics
            opp_season_stats: Opponent season statistics
            playoff_scaling: Playoff scaling factors
            season_scaling: Season scaling factors
            skip_season: If True, skip season calculations for efficiency
            
        Returns:
            Dictionary with playoff/season probabilities and deficiencies
        """
        # Playoff metrics
        playoff_stats, playoff_lineup = self.roster_manager.get_optimal_lineup_stats(
            proposed_roster.all_players,
            limit_to_active=True,
            use_playoff=True,
            opponent_stats_list=opp_playoff_stats,
            scaling=playoff_scaling,
            stat_analyzer=self.stat_analyzer
        )
        
        playoff_prob = self.stat_analyzer.calculate_average_win_probability(
            playoff_stats, opp_playoff_stats, playoff_scaling
        )
        
        playoff_deficiency = self.position_analyzer.calculate_deficiency(
            playoff_lineup, lineup_size=10
        )
        
        # Season metrics (if not skipped)
        season_prob = 0.0
        season_deficiency = 0
        
        if not skip_season:
            season_stats, season_lineup = self.roster_manager.get_optimal_lineup_stats(
                proposed_roster.all_players,
                limit_to_active=True,
                use_playoff=False,
                opponent_stats_list=opp_season_stats,
                scaling=season_scaling,
                stat_analyzer=self.stat_analyzer
            )
            
            season_prob = self.stat_analyzer.calculate_average_win_probability(
                season_stats, opp_season_stats, season_scaling
            )
            
            season_deficiency = self.position_analyzer.calculate_deficiency(
                season_lineup, lineup_size=10
            )
        
        return {
            'playoff_prob': playoff_prob,
            'season_prob': season_prob,
            'playoff_deficiency': playoff_deficiency,
            'season_deficiency': season_deficiency
        }
    
    def _evaluate_add_moves(
        self,
        roster: Roster,
        free_agents: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool
    ) -> list[dict[str, Any]]:
        """Evaluate pure add moves when roster is under limit."""
        logger.info(f"Evaluating {len(free_agents)} free agents...")
        moves = []
        
        for i, fa in enumerate(free_agents):
            if i % 50 == 0 and i > 0:
                logger.debug(f"Evaluated {i}/{len(free_agents)} free agents...")
            
            # Create proposed roster
            proposed_roster = self._create_proposed_roster(
                roster,
                players_to_add=[fa],
                include_il_players=include_il_players
            )
            
            # Calculate metrics
            metrics = self._calculate_proposed_metrics(
                proposed_roster, opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling
            )
            
            playoff_diff = metrics['playoff_prob'] - baseline['playoff_prob']
            season_diff = metrics['season_prob'] - baseline['season_prob']
            
            # Only consider if doesn't worsen positions significantly
            if metrics['playoff_deficiency'] > baseline['playoff_deficiency']:
                continue
            
            # Only recommend if improves at least one metric
            if playoff_diff > 0 or season_diff > 0:
                moves.append({
                    'Type': 'ADD',
                    'Action': 'Add FA',
                    'Player': fa.name,
                    'Playoff_WinProb': metrics['playoff_prob'],
                    'Playoff_Diff': playoff_diff,
                    'Season_WinProb': metrics['season_prob'],
                    'Season_Diff': season_diff,
                    'Playoff_Deficiency': metrics['playoff_deficiency'],
                    'Season_Deficiency': metrics['season_deficiency'],
                    'Player_Value': fa.player_value
                })
        
        logger.info(f"Found {len(moves)} beneficial adds")
        return moves
    
    def _evaluate_drop_moves(
        self,
        roster: Roster,
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool
    ) -> list[dict[str, Any]]:
        """Evaluate pure drop moves when roster is over limit."""
        eligible_players = self._get_eligible_players(roster, include_il_players)
        
        logger.info(f"Evaluating drops from {len(eligible_players)} players...")
        moves = []
        
        # Try dropping each eligible player
        for player in eligible_players:
            # Create proposed roster
            proposed_roster = self._create_proposed_roster(
                roster,
                players_to_remove=[player],
                include_il_players=include_il_players
            )
            
            # Calculate metrics
            metrics = self._calculate_proposed_metrics(
                proposed_roster, opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling
            )
            
            moves.append({
                'Type': 'DROP',
                'Action': 'Drop Player',
                'Player': player.name,
                'Playoff_WinProb': metrics['playoff_prob'],
                'Playoff_Diff': metrics['playoff_prob'] - baseline['playoff_prob'],
                'Season_WinProb': metrics['season_prob'],
                'Season_Diff': metrics['season_prob'] - baseline['season_prob'],
                'Playoff_Deficiency': metrics['playoff_deficiency'],
                'Season_Deficiency': metrics['season_deficiency'],
                'Position_Balanced': metrics['playoff_deficiency'] <= baseline['playoff_deficiency'],
                'Player_Value': player.player_value
            })
        
        logger.info(f"Evaluated {len(moves)} drop scenarios")
        return moves
    
    def _evaluate_swaps_and_trades(
        self,
        roster: Roster,
        free_agents: list[Player],
        opponents: dict[str, Roster],
        baseline: dict[str, Any],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        **kwargs: Any
    ) -> list[dict[str, Any]]:
        """Evaluate waiver swaps and trade proposals."""
        moves = []
        
        ignored_teams = kwargs.get('ignored_teams', set())
        offered_trades = kwargs.get('offered_trades', set())
        
        # Get opponent stats
        opp_playoff_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, limit_to_active=True, use_playoff=True
            )[0]
            for opp in opponents.values()
        ]
        
        opp_season_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, limit_to_active=True, use_playoff=False
            )[0]
            for opp in opponents.values()
        ]
        
        # 1. WAIVER SWAPS
        logger.info("Evaluating waiver swaps...")
        waiver_moves = self._evaluate_waiver_swaps(
            roster, free_agents, baseline,
            opp_playoff_stats, opp_season_stats,
            playoff_scaling, season_scaling,
            include_il_players
        )
        moves.extend(waiver_moves)
        
        # 2. TRADES
        logger.info("Evaluating trade scenarios...")
        trade_moves = self._evaluate_trades(
            roster, opponents, baseline,
            opp_playoff_stats, opp_season_stats,
            playoff_scaling, season_scaling,
            ignored_teams, offered_trades,
            include_il_players=False
        )
        moves.extend(trade_moves)
        
        logger.info(f"Found {len(moves)} total swap/trade opportunities")
        return moves
    
    def _evaluate_waiver_swaps(
        self,
        roster: Roster,
        free_agents: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool
    ) -> list[dict[str, Any]]:
        """Evaluate waiver wire swaps (drop + add) with dominance optimization."""
        moves = []
        
        num_teams = len(opp_season_stats) + 1
        trade_threshold = (self.config.active_roster_size * num_teams) / 2
        
        # Get eligible players for dropping
        eligible_players = self._get_eligible_players(roster, include_il_players)
        droppable = [
            p for p in eligible_players
            if p.value_rank and p.value_rank > trade_threshold
        ]
        
        logger.debug(f"Testing {len(droppable)} droppable × {len(free_agents)} FAs")
        
        # Build dominance cache for free agents (using playoff stats as primary)
        dominance_cache = PlayerDominanceCache(use_playoff=True)
        dominance_cache.build_dominance_map(free_agents)
        
        evaluations_skipped = 0
        evaluations_performed = 0
        
        for drop_player in droppable:
            # Reset cache for each player we're considering dropping
            dominance_cache.reset()
            
            for add_player in free_agents:
                # Skip if this player should be skipped based on dominance
                if dominance_cache.should_skip(add_player):
                    evaluations_skipped += 1
                    continue
                
                evaluations_performed += 1
                
                # Create proposed roster
                proposed_roster = self._create_proposed_roster(
                    roster,
                    players_to_add=[add_player],
                    players_to_remove=[drop_player],
                    include_il_players=include_il_players
                )
                
                # Calculate playoff metrics first
                playoff_metrics = self._calculate_proposed_metrics(
                    proposed_roster, opp_playoff_stats, opp_season_stats,
                    playoff_scaling, season_scaling,
                    skip_season=True
                )
                
                playoff_diff = playoff_metrics['playoff_prob'] - baseline['playoff_prob']
                
                # Check position constraint
                if playoff_metrics['playoff_deficiency'] > baseline['playoff_deficiency']:
                    if playoff_diff < 0:
                            dominance_cache.mark_failed(add_player)
                    continue
                
                # Only calculate season if playoff doesn't improve
                season_prob = 0.0
                season_deficiency = 0
                season_diff = 0.0
                
                if playoff_diff == 0:
                    full_metrics = self._calculate_proposed_metrics(
                        proposed_roster, opp_playoff_stats, opp_season_stats,
                        playoff_scaling, season_scaling
                    )

                    if full_metrics['season_deficiency'] > baseline['season_deficiency']:
                        if season_diff <= 0:
                            dominance_cache.mark_failed(add_player)
                        continue

                    season_prob = full_metrics['season_prob']
                    season_deficiency = full_metrics['season_deficiency']
                    season_diff = season_prob - baseline['season_prob']
                
                # Check if this swap improves anything
                if playoff_diff > 0 or season_diff > 0:
                    moves.append({
                        'Type': 'WAIVER',
                        'Action': f"Drop {drop_player.name}",
                        'Player': f"Add {add_player.name}",
                        'Playoff_WinProb': playoff_metrics['playoff_prob'],
                        'Playoff_Diff': playoff_diff,
                        'Season_WinProb': season_prob,
                        'Season_Diff': season_diff,
                        'Playoff_Deficiency': playoff_metrics['playoff_deficiency'],
                        'Season_Deficiency': season_deficiency,
                        'Value_Delta': add_player.player_value - drop_player.player_value
                    })
                else:
                    # This player failed to improve - mark for dominance cache
                    dominance_cache.mark_failed(add_player)
        
        logger.debug(f"Waiver optimization: {evaluations_performed} evaluations performed, "
                    f"{evaluations_skipped} skipped via dominance")
        
        return moves
    
    def _evaluate_trades(
        self,
        roster: Roster,
        opponents: dict[str, Roster],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        ignored_teams: set[str],
        offered_trades: set[tuple[str, str]],
        include_il_players: bool
    ) -> list[dict[str, Any]]:
        """Evaluate trade proposals with dominance optimization."""
        moves = []
        
        # Calculate threshold for "valuable" players
        num_teams = len(opponents) + 1
        trade_threshold = (self.config.lineup_size * num_teams)
        
        # Get tradeable players from opponents
        tradeable = self.roster_manager.get_tradeable_players(
            opponents, ignored_teams
        )
        
        if not tradeable:
            logger.warning("No tradeable players found from opponents")
            return moves
        
        logger.debug(f"Evaluating {len(tradeable)} tradeable players")
        
        # Get eligible players for trading
        eligible_players = self._get_eligible_players(roster, include_il_players)
        valuable_players = [
            p for p in eligible_players
            if p.value_rank and p.value_rank <= trade_threshold
        ]
        
        logger.debug(f"Considering trades with {len(valuable_players)} valuable players")
        
        # Extract just the players from tradeable (ignore owners for dominance check)
        tradeable_players = [player for player, _ in tradeable]
        
        # Build dominance cache for tradeable players
        dominance_cache = PlayerDominanceCache(use_playoff=True)
        dominance_cache.build_dominance_map(tradeable_players)
        
        evaluations_skipped = 0
        evaluations_performed = 0
        
        for my_player in valuable_players:
            # Reset cache for each of our players
            dominance_cache.reset()
            
            for opp_player, opp_owner in tradeable:
                # Skip if already offered
                trade_key = (my_player.normalized_name, opp_player.normalized_name)
                if trade_key in offered_trades:
                    continue
                
                # Skip if opponent player is worse ranked
                opp_rank = opp_player.ninecat_rank if self.config.league_mode == '9CAT' else opp_player.yahoo_rank
                my_rank = my_player.ninecat_rank if self.config.league_mode == '9CAT' else my_player.yahoo_rank
                
                if opp_rank and my_rank and opp_rank < my_rank:
                    continue
                
                # Skip if this player should be skipped based on dominance
                if dominance_cache.should_skip(opp_player):
                    evaluations_skipped += 1
                    continue
                
                evaluations_performed += 1
                
                # Create proposed roster
                proposed_roster = self._create_proposed_roster(
                    roster,
                    players_to_add=[opp_player],
                    players_to_remove=[my_player],
                    include_il_players=True
                )
                
                # Calculate playoff metrics first
                playoff_metrics = self._calculate_proposed_metrics(
                    proposed_roster, opp_playoff_stats, opp_season_stats,
                    playoff_scaling, season_scaling,
                    skip_season=True
                )
                
                playoff_diff = playoff_metrics['playoff_prob'] - baseline['playoff_prob']
                
                # Check position constraint
                if playoff_metrics['playoff_deficiency'] > baseline['playoff_deficiency']:
                    continue
                
                # Only calculate season if playoff doesn't improve
                season_prob = 0.0
                season_deficiency = 0
                season_diff = 0.0
                
                if playoff_diff == 0:
                    full_metrics = self._calculate_proposed_metrics(
                        proposed_roster, opp_playoff_stats, opp_season_stats,
                        playoff_scaling, season_scaling
                    )

                    if full_metrics['season_deficiency'] > baseline['season_deficiency']:
                        continue

                    season_prob = full_metrics['season_prob']
                    season_deficiency = full_metrics['season_deficiency']
                    season_diff = season_prob - baseline['season_prob']
                
                # Only recommend if improves at least one metric
                if playoff_diff > 0 or season_diff > 0:
                    moves.append({
                        'Type': 'TRADE',
                        'Action': f"Trade {my_player.name}",
                        'Player': f"Get {opp_player.name} ({opp_owner})",
                        'Playoff_WinProb': playoff_metrics['playoff_prob'],
                        'Playoff_Diff': playoff_diff,
                        'Season_WinProb': season_prob,
                        'Season_Diff': season_diff,
                        'Playoff_Deficiency': playoff_metrics['playoff_deficiency'],
                        'Season_Deficiency': season_deficiency,
                        'Value_Delta': opp_player.player_value - my_player.player_value
                    })
                else:
                    # This player failed to improve - mark for dominance cache
                    dominance_cache.mark_failed(opp_player)
        
        logger.debug(f"Trade optimization: {evaluations_performed} evaluations performed, "
                    f"{evaluations_skipped} skipped via dominance")
        
        return moves