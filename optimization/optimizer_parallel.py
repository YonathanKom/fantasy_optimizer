"""Fantasy basketball roster optimization - Parallelized implementation."""

from typing import Any
from concurrent.futures import ProcessPoolExecutor, as_completed
import multiprocessing as mp

from config.league_presets import LeagueConfig
from models.player import Player
from models.roster import Roster
from optimization.position_analyzer import PositionAnalyzer
from optimization.roster_manager import RosterManager
from optimization.evaluators import (
    AddMoveEvaluator,
    DropMoveEvaluator, 
    WaiverSwapEvaluator,
    TradeEvaluator
)
from services.statistical_analyzer import StatisticalAnalyzer
from utils.logging_config import get_logger

logger = get_logger(__name__)


class FantasyOptimizer:
    """
    Main optimizer for fantasy basketball roster decisions.
    
    Evaluates potential moves including:
    - Pure adds (when roster is under limit)
    - Pure drops (when roster is over limit)
    - Waiver swaps (drop + add)
    - Trade proposals
    
    Uses parallel processing for faster evaluation.
    """
    
    def __init__(self, league_config: LeagueConfig, max_workers: int | None = None):
        """
        Initialize optimizer with league configuration.
        
        Args:
            league_config: League-specific settings
            max_workers: Maximum worker processes (None = CPU count)
        """
        self.config = league_config
        self.position_analyzer = PositionAnalyzer(league_config)
        self.roster_manager = RosterManager(league_config.active_roster_size)
        self.stat_analyzer = StatisticalAnalyzer(league_config.active_roster_size)
        self.max_workers = max_workers or mp.cpu_count()
        
        logger.info(f"Initialized FantasyOptimizer for {league_config.name.value} league")
        logger.info(f"Using {self.max_workers} worker processes")
    
    def optimize(
        self,
        my_roster: Roster,
        opponents: dict[str, Roster],
        free_agents: list[Player],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool = False,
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
            **kwargs: Additional parameters (ignored_teams, offered_trades, ignore_matchup_teams, etc.)
            
        Returns:
            List of move dictionaries sorted by win probability improvement
        """
        logger.info("=" * 60)
        logger.info("Starting parallel roster optimization")
        logger.info(f"Include IL players: {include_il_players}")
        logger.info("=" * 60)

        # Build excluded matchup indices
        ignore_matchup_teams = kwargs.get('ignore_matchup_teams', set())
        excluded_matchup_indices = self._build_excluded_indices(opponents, ignore_matchup_teams)

        if excluded_matchup_indices:
            excluded_teams = [list(opponents.keys())[i] for i in excluded_matchup_indices]
            logger.info(f"Excluding {len(excluded_matchup_indices)} teams from matchup calculations: {excluded_teams}")
        
        # Get opponent stats
        opp_playoff_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, excluded_matchup_indices, limit_to_active=True, use_playoff=True
            )[0]
            for opp in opponents.values()
        ]
        
        opp_season_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, excluded_matchup_indices, limit_to_active=True, use_playoff=False
            )[0]
            for opp in opponents.values()
        ]
        
        # Calculate baseline metrics
        baseline_result = self._calculate_baseline_metrics(
            my_roster, opp_playoff_stats, opp_season_stats,
            playoff_scaling, season_scaling, excluded_matchup_indices
        )
        
        logger.info(f"Baseline playoff deficiency: {baseline_result['playoff_deficiency']}")
        logger.info(f"Baseline season deficiency: {baseline_result['season_deficiency']}")
        logger.info(f"Current playoff win probability: {baseline_result['playoff_prob']:.2%}")
        logger.info(f"Current season win probability: {baseline_result['season_prob']:.2%}")
        
        # Get tradeable players if in swap/trade mode
        tradeable_players = None
        # Determine optimization mode
        roster_size = my_roster.active_count
        target_size = self.config.active_roster_size
        if roster_size == target_size and opponents:
            ignored_teams = kwargs.get('ignored_teams', set())
            tradeable = self.roster_manager.get_tradeable_players(opponents, ignored_teams)
            tradeable_players = [player for player, _ in tradeable] if tradeable else None
        
        moves: list[dict[str, Any]] = []
        
        if roster_size < target_size:
            logger.info(f"Mode: ADD ({target_size - roster_size} spots available)")
            moves = self._evaluate_add_moves_parallel(
                my_roster, free_agents, baseline_result,
                opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling,
                include_il_players, excluded_matchup_indices
            )
        
        elif roster_size > target_size:
            logger.info(f"Mode: DROP ({roster_size - target_size} players over)")
            moves = self._evaluate_drop_moves_parallel(
                my_roster, baseline_result,
                opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling,
                include_il_players, excluded_matchup_indices
            )
        
        else:
            logger.info("Mode: SWAP/TRADE")
            moves = self._evaluate_swaps_and_trades_parallel(
                my_roster, free_agents, opponents,
                baseline_result, playoff_scaling, season_scaling,
                include_il_players, excluded_matchup_indices, **kwargs
            )
        
        # Sort by playoff diff first, then season diff
        moves.sort(key=lambda x: (x.get('Playoff_Diff', 0), x.get('Season_Diff', 0)))
        
        logger.info(f"Found {len(moves)} potential moves")
        logger.info("=" * 60)
        
        return moves
    
    def _build_excluded_indices(
        self,
        opponents: dict[str, Roster],
        ignore_matchup_teams: set[str]
    ) -> set[int]:
        """
        Build set of opponent indices to exclude from matchup calculations.
        
        Args:
            opponents: Dictionary of opponent rosters
            ignore_matchup_teams: Set of team names to exclude
            
        Returns:
            Set of indices to exclude
        """
        excluded_indices = set()
        for i, owner in enumerate(opponents.keys()):
            if owner in ignore_matchup_teams:
                excluded_indices.add(i)
        
        return excluded_indices

    def _calculate_baseline_metrics(
        self,
        my_roster: Roster,
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        excluded_matchup_indices: set[int]
    ) -> dict[str, Any]:
        """Calculate baseline metrics including optimal lineup and deficiency."""
        # Get optimal playoff lineup and stats
        playoff_stats, playoff_lineup = self.roster_manager.get_optimal_lineup_stats(
            my_roster.all_players,
            excluded_matchup_indices,
            limit_to_active=True,
            use_playoff=True,
            opponent_stats_list=opp_playoff_stats,
            scaling=playoff_scaling,
        )
        
        playoff_prob = self.stat_analyzer.calculate_average_win_probability(
            playoff_stats, 
            opp_playoff_stats, 
            playoff_scaling,
            excluded_indices=excluded_matchup_indices
        )
        
        playoff_deficiency = self.position_analyzer.calculate_deficiency(
            playoff_lineup, lineup_size=10
        )
        
        # Get optimal season lineup and stats
        season_stats, season_lineup = self.roster_manager.get_optimal_lineup_stats(
            my_roster.all_players,
            excluded_matchup_indices,
            limit_to_active=True,
            use_playoff=False,
            opponent_stats_list=opp_season_stats,
            scaling=season_scaling,
        )
        
        season_prob = self.stat_analyzer.calculate_average_win_probability(
            season_stats, 
            opp_season_stats, 
            season_scaling,
            excluded_indices=excluded_matchup_indices
        )
        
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
    
    def _evaluate_add_moves_parallel(
        self,
        roster: Roster,
        free_agents: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int]
    ) -> list[dict[str, Any]]:
        """Evaluate pure add moves in parallel."""
        logger.info(f"Evaluating {len(free_agents)} free agents in parallel...")
        
        evaluator = AddMoveEvaluator(self.config)
        
        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            futures = executor.map(
                evaluator.evaluate_batch,
                evaluator.create_batches(
                    roster, free_agents, baseline,
                    opp_playoff_stats, opp_season_stats,
                    playoff_scaling, season_scaling,
                    include_il_players, excluded_matchup_indices,
                    self.max_workers
                ),
                chunksize=1
            )
            
            moves = []
            for batch_moves in futures:
                moves.extend(batch_moves)
        
        moves.sort(key=lambda x: x.get('Player_Value', 0))
        logger.info(f"Found {len(moves)} beneficial adds")
        return moves
    
    def _evaluate_drop_moves_parallel(
        self,
        roster: Roster,
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int]
    ) -> list[dict[str, Any]]:
        """Evaluate pure drop moves in parallel."""
        eligible_players = roster.all_players
        
        logger.info(f"Evaluating drops from {len(eligible_players)} players in parallel...")
        
        evaluator = DropMoveEvaluator(self.config)
        
        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            futures = executor.map(
                evaluator.evaluate_batch,
                evaluator.create_batches(
                    roster, list(eligible_players), baseline,
                    opp_playoff_stats, opp_season_stats,
                    playoff_scaling, season_scaling,
                    include_il_players, excluded_matchup_indices,
                    self.max_workers
                ),
                chunksize=1
            )
            
            moves = []
            for batch_moves in futures:
                moves.extend(batch_moves)
        
        moves.sort(key=lambda x: x.get('Player_Value', 0), reverse=True)
        logger.info(f"Evaluated {len(moves)} drop scenarios")
        return moves
    
    def _evaluate_swaps_and_trades_parallel(
        self,
        roster: Roster,
        free_agents: list[Player],
        opponents: dict[str, Roster],
        baseline: dict[str, Any],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int],
        **kwargs: Any
    ) -> list[dict[str, Any]]:
        """Evaluate waiver swaps and trade proposals in parallel."""
        moves = []
        
        ignored_teams = kwargs.get('ignored_teams', set())
        offered_trades = kwargs.get('offered_trades', set())
        
        # Get opponent stats
        opp_playoff_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, excluded_matchup_indices, limit_to_active=True, use_playoff=True
            )[0]
            for opp in opponents.values()
        ]
        
        opp_season_stats = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players, excluded_matchup_indices, limit_to_active=True, use_playoff=False
            )[0]
            for opp in opponents.values()
        ]
        
        # 1. WAIVER SWAPS (parallel)
        logger.info("Evaluating waiver swaps in parallel...")
        waiver_moves = self._evaluate_waiver_swaps_parallel(
            roster, free_agents, baseline,
            opp_playoff_stats, opp_season_stats,
            playoff_scaling, season_scaling,
            include_il_players, excluded_matchup_indices
        )
        moves.extend(waiver_moves)
        
        # 2. TRADES (parallel)
        if not self.config.after_trade_deadline:
            logger.info("Evaluating trade scenarios in parallel...")
            trade_moves = self._evaluate_trades_parallel(
                roster, opponents, baseline,
                opp_playoff_stats, opp_season_stats,
                playoff_scaling, season_scaling,
                ignored_teams, offered_trades,
                excluded_matchup_indices
            )
            moves.extend(trade_moves)

        moves.sort(key=lambda x: x.get('Value_Delta', 0))
        logger.info(f"Found {len(moves)} total swap/trade opportunities")
        return moves
    
    def _evaluate_waiver_swaps_parallel(
        self,
        roster: Roster,
        free_agents: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int]
    ) -> list[dict[str, Any]]:
        """Evaluate waiver wire swaps in parallel."""
        num_teams = len(opp_season_stats) + 1
        trade_threshold = (self.config.active_roster_size * num_teams) / 2
        
        eligible_players = roster.all_players if include_il_players else roster.active_players
        droppable = [
            p for p in eligible_players
            if p.value_rank and p.value_rank > trade_threshold
        ]
        
        logger.debug(f"Testing {len(droppable)} droppable × {len(free_agents)} FAs in parallel")
        
        evaluator = WaiverSwapEvaluator(self.config)
        
        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            futures = executor.map(
                evaluator.evaluate_batch,
                evaluator.create_batches(
                    roster, droppable, free_agents, baseline,
                    opp_playoff_stats, opp_season_stats,
                    playoff_scaling, season_scaling,
                    include_il_players, excluded_matchup_indices,
                    self.max_workers
                ),
                chunksize=1
            )
            
            moves = []
            total_performed = 0
            total_skipped = 0
            
            for batch_result in futures:
                moves.extend(batch_result['moves'])
                total_performed += batch_result['evaluations_performed']
                total_skipped += batch_result['evaluations_skipped']
        
        logger.debug(f"Waiver optimization: {total_performed} evaluations performed, "
                    f"{total_skipped} skipped via dominance")
        
        return moves
    
    def _evaluate_trades_parallel(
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
        excluded_matchup_indices: set[int]
    ) -> list[dict[str, Any]]:
        """Evaluate trade proposals in parallel."""
        num_teams = len(opponents) + 1
        trade_threshold = (self.config.lineup_size * num_teams)
        
        tradeable = self.roster_manager.get_tradeable_players(
            opponents, ignored_teams
        )
        
        if not tradeable:
            logger.warning("No tradeable players found from opponents")
            return []
        
        logger.debug(f"Evaluating {len(tradeable)} tradeable players in parallel")
        
        valuable_players = [
            p for p in roster.all_players
            if p.value_rank and p.value_rank <= trade_threshold
        ]
        
        logger.debug(f"Considering trades with {len(valuable_players)} valuable players")
        
        evaluator = TradeEvaluator(self.config)
        
        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            futures = executor.map(
                evaluator.evaluate_batch,
                evaluator.create_batches(
                    roster, valuable_players, tradeable, baseline,
                    opp_playoff_stats, opp_season_stats,
                    playoff_scaling, season_scaling,
                    offered_trades, excluded_matchup_indices, self.max_workers,
                    self.config.league_mode
                ),
                chunksize=1
            )
            
            moves = []
            total_performed = 0
            total_skipped = 0
            
            for batch_result in futures:
                moves.extend(batch_result['moves'])
                total_performed += batch_result['evaluations_performed']
                total_skipped += batch_result['evaluations_skipped']
        
        logger.debug(f"Trade optimization: {total_performed} evaluations performed, "
                    f"{total_skipped} skipped via dominance")
        
        return moves