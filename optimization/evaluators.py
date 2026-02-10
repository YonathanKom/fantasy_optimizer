"""Move evaluators for parallel processing."""

from typing import Any
import numpy as np

from config.league_presets import LeagueConfig
from models.player import Player
from models.roster import Roster
from optimization.dominance_cache import PlayerDominanceCache
from optimization.metrics_calculator import MetricsCalculator
from utils.logging_config import get_logger

logger = get_logger(__name__)


class BaseMoveEvaluator:
    """Base class for move evaluators."""
    
    def __init__(self, league_config: LeagueConfig):
        self.config = league_config
    
    def _create_proposed_roster(
        self,
        roster: Roster,
        players_to_add: list[Player] | None = None,
        players_to_remove: list[Player] | None = None,
        include_il_players: bool = True
    ) -> Roster:
        """Create a proposed roster after applying changes."""
        players_to_add = players_to_add or []
        players_to_remove = players_to_remove or []
        
        if include_il_players:
            base_players = roster.all_players
        else:
            base_players = roster.active_players
        
        new_players = [p for p in base_players if p not in players_to_remove]
        new_players.extend(players_to_add)
        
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


class AddMoveEvaluator(BaseMoveEvaluator):
    """Evaluates pure add moves."""
    
    def create_batches(
        self,
        roster: Roster,
        free_agents: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int],
        num_workers: int
    ) -> list[dict[str, Any]]:
        """Create batches for parallel processing."""
        batch_size = max(1, len(free_agents) // num_workers)
        batches = []
        
        for i in range(0, len(free_agents), batch_size):
            batch_fas = free_agents[i:i + batch_size]
            batches.append({
                'roster': roster,
                'free_agents': batch_fas,
                'baseline': baseline,
                'opp_playoff_stats': opp_playoff_stats,
                'opp_season_stats': opp_season_stats,
                'playoff_scaling': playoff_scaling,
                'season_scaling': season_scaling,
                'include_il_players': include_il_players,
                'excluded_matchup_indices': excluded_matchup_indices,
                'config': self.config
            })
        
        return batches
    
    @staticmethod
    def evaluate_batch(batch_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Evaluate a batch of add moves."""
        roster = batch_data['roster']
        free_agents = batch_data['free_agents']
        baseline = batch_data['baseline']
        
        calculator = MetricsCalculator(
            batch_data['config'],
            batch_data['opp_playoff_stats'],
            batch_data['opp_season_stats'],
            batch_data['playoff_scaling'],
            batch_data['season_scaling'],
            batch_data['excluded_matchup_indices']
        )
        
        moves = []
        
        for fa in free_agents:
            # Create proposed roster
            base_players = list(roster.all_players)
            
            new_players = base_players + [fa]
            
            proposed_roster = Roster(
                owner=roster.owner,
                active_players=new_players,
                il_players=[]
            )
            
            # Calculate metrics
            metrics = calculator.calculate_proposed_metrics(proposed_roster)
            
            playoff_diff = metrics['playoff_prob'] - baseline['playoff_prob']
            season_diff = metrics['season_prob'] - baseline['season_prob']
            
            # Only consider if doesn't worsen positions significantly
            if (metrics['playoff_deficiency'] > baseline['playoff_deficiency'] or
                (playoff_diff == 0 and metrics['season_deficiency'] > baseline['season_deficiency'])):
                continue
            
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
                'Player_Value': fa.playoff_value
            })
        
        return moves


class DropMoveEvaluator(BaseMoveEvaluator):
    """Evaluates pure drop moves."""
    
    def create_batches(
        self,
        roster: Roster,
        eligible_players: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int],
        num_workers: int
    ) -> list[dict[str, Any]]:
        """Create batches for parallel processing."""
        batch_size = max(1, len(eligible_players) // num_workers)
        batches = []
        
        for i in range(0, len(eligible_players), batch_size):
            batch_players = eligible_players[i:i + batch_size]
            batches.append({
                'roster': roster,
                'players': batch_players,
                'baseline': baseline,
                'opp_playoff_stats': opp_playoff_stats,
                'opp_season_stats': opp_season_stats,
                'playoff_scaling': playoff_scaling,
                'season_scaling': season_scaling,
                'include_il_players': include_il_players,
                'excluded_matchup_indices': excluded_matchup_indices,
                'config': self.config
            })
        
        return batches
    
    @staticmethod
    def evaluate_batch(batch_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Evaluate a batch of drop moves."""
        roster = batch_data['roster']
        players = batch_data['players']
        baseline = batch_data['baseline']
        
        calculator = MetricsCalculator(
            batch_data['config'],
            batch_data['opp_playoff_stats'],
            batch_data['opp_season_stats'],
            batch_data['playoff_scaling'],
            batch_data['season_scaling'],
            batch_data['excluded_matchup_indices']
        )
        
        moves = []
        
        for player in players:
            # Create proposed roster
            base_players = list(roster.all_players)
            
            new_players = [p for p in base_players if p != player]
            
            proposed_roster = Roster(
                owner=roster.owner,
                active_players=new_players,
                il_players=[]
            )
            
            # Calculate metrics
            metrics = calculator.calculate_proposed_metrics(proposed_roster)
            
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
                'Player_Value': player.playoff_value
            })
        
        return moves


class WaiverSwapEvaluator(BaseMoveEvaluator):
    """Evaluates waiver swap moves."""
    
    def create_batches(
        self,
        roster: Roster,
        droppable: list[Player],
        free_agents: list[Player],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        include_il_players: bool,
        excluded_matchup_indices: set[int],
        num_workers: int
    ) -> list[dict[str, Any]]:
        """Create batches of (drop, add) combinations for parallel processing."""
        # Create all combinations
        combinations = [
            (drop_p, add_p) 
            for drop_p in droppable 
            for add_p in free_agents
        ]
        
        # Split into batches
        batch_size = max(1, len(combinations) // num_workers)
        batches = []
        
        for i in range(0, len(combinations), batch_size):
            batch_combos = combinations[i:i + batch_size]
            batches.append({
                'roster': roster,
                'combinations': batch_combos,
                'free_agents': free_agents,
                'baseline': baseline,
                'opp_playoff_stats': opp_playoff_stats,
                'opp_season_stats': opp_season_stats,
                'playoff_scaling': playoff_scaling,
                'season_scaling': season_scaling,
                'include_il_players': include_il_players,
                'excluded_matchup_indices': excluded_matchup_indices,
                'config': self.config
            })
        
        return batches
    
    @staticmethod
    def evaluate_batch(batch_data: dict[str, Any]) -> dict[str, Any]:
        """Evaluate a batch of waiver swaps with dominance optimization."""
        roster = batch_data['roster']
        combinations = batch_data['combinations']
        free_agents = batch_data['free_agents']
        baseline = batch_data['baseline']
        include_il_players = batch_data['include_il_players']
        
        calculator = MetricsCalculator(
            batch_data['config'],
            batch_data['opp_playoff_stats'],
            batch_data['opp_season_stats'],
            batch_data['playoff_scaling'],
            batch_data['season_scaling'],
            batch_data['excluded_matchup_indices']
        )
        
        # Build dominance cache for this batch
        dominance_cache = PlayerDominanceCache(use_playoff=True)
        dominance_cache.build_dominance_map(free_agents)
        
        moves = []
        evaluations_skipped = 0
        evaluations_performed = 0
        
        # Group by drop player for cache efficiency
        from collections import defaultdict
        by_drop = defaultdict(list)
        for drop_p, add_p in combinations:
            by_drop[drop_p].append(add_p)
        
        for drop_player, add_players in by_drop.items():
            # Reset cache for each drop player
            dominance_cache.reset()
            
            for add_player in add_players:
                # Skip if dominated
                if dominance_cache.should_skip(add_player):
                    evaluations_skipped += 1
                    continue
                
                evaluations_performed += 1
                
                # Create proposed roster
                if include_il_players:
                    base_players = list(roster.all_players)
                else:
                    base_players = list(roster.active_players)
                
                new_players = [p for p in base_players if p != drop_player]
                new_players.append(add_player)
                
                proposed_roster = Roster(
                    owner=roster.owner,
                    active_players=new_players if include_il_players else new_players,
                    il_players=[] if include_il_players else roster.il_players
                )
                
                # Calculate playoff metrics first
                metrics = calculator.calculate_proposed_metrics(
                    proposed_roster
                )
                
                playoff_diff = metrics['playoff_prob'] - baseline['playoff_prob']
                
                # Check position constraint
                if metrics['playoff_deficiency'] > baseline['playoff_deficiency']:
                    if playoff_diff < 0:
                        dominance_cache.mark_failed(add_player)
                    continue

                season_diff = metrics['season_prob'] - baseline['season_prob']
                
                if playoff_diff == 0:                    
                    if metrics['season_deficiency'] > baseline['season_deficiency']:
                        if season_diff <= 0:
                            dominance_cache.mark_failed(add_player)
                        continue
                
                # Check if this swap improves anything
                if playoff_diff > 0 or (playoff_diff == 0 and season_diff > 0):
                    moves.append({
                        'Type': 'WAIVER',
                        'Action': f"Drop {drop_player.name}",
                        'Player': f"Add {add_player.name}",
                        'Playoff_WinProb': metrics['playoff_prob'],
                        'Playoff_Diff': playoff_diff,
                        'Season_WinProb': metrics.get('season_prob', 0),
                        'Season_Diff': season_diff,
                        'Playoff_Deficiency': metrics['playoff_deficiency'],
                        'Season_Deficiency': metrics.get('season_deficiency', 0),
                        'Value_Delta': add_player.playoff_value - drop_player.playoff_value
                    })
                else:
                    dominance_cache.mark_failed(add_player)
        
        return {
            'moves': moves,
            'evaluations_performed': evaluations_performed,
            'evaluations_skipped': evaluations_skipped
        }


class TradeEvaluator(BaseMoveEvaluator):
    """Evaluates trade proposals."""
    
    def create_batches(
        self,
        roster: Roster,
        valuable_players: list[Player],
        tradeable: list[tuple[Player, str]],
        baseline: dict[str, Any],
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        offered_trades: set[tuple[str, str]],
        excluded_matchup_indices: set[int],
        num_workers: int,
        league_mode: str
    ) -> list[dict[str, Any]]:
        """Create batches of (my_player, opp_player) combinations."""
        # Create all valid combinations
        combinations = []
        for my_player in valuable_players:
            my_rank = (my_player.ninecat_rank if league_mode == '9CAT' 
                      else my_player.yahoo_rank)
            
            for opp_player, opp_owner in tradeable:
                # Skip if already offered
                trade_key = (my_player.normalized_name, opp_player.normalized_name)
                if trade_key in offered_trades:
                    continue
                
                # Skip if opponent player is worse ranked
                opp_rank = (opp_player.ninecat_rank if league_mode == '9CAT'
                           else opp_player.yahoo_rank)
                
                if opp_rank and my_rank and opp_rank < my_rank:
                    continue
                
                combinations.append((my_player, opp_player, opp_owner))
        
        # Split into batches
        batch_size = max(1, len(combinations) // num_workers)
        batches = []
        
        for i in range(0, len(combinations), batch_size):
            batch_combos = combinations[i:i + batch_size]
            batches.append({
                'roster': roster,
                'combinations': batch_combos,
                'tradeable': tradeable,
                'baseline': baseline,
                'opp_playoff_stats': opp_playoff_stats,
                'opp_season_stats': opp_season_stats,
                'playoff_scaling': playoff_scaling,
                'season_scaling': season_scaling,
                'excluded_matchup_indices': excluded_matchup_indices,
                'config': self.config
            })
        
        return batches
    
    @staticmethod
    def evaluate_batch(batch_data: dict[str, Any]) -> dict[str, Any]:
        """Evaluate a batch of trades with dominance optimization."""
        roster = batch_data['roster']
        combinations = batch_data['combinations']
        tradeable = batch_data['tradeable']
        baseline = batch_data['baseline']
        
        calculator = MetricsCalculator(
            batch_data['config'],
            batch_data['opp_playoff_stats'],
            batch_data['opp_season_stats'],
            batch_data['playoff_scaling'],
            batch_data['season_scaling'],
            batch_data['excluded_matchup_indices']
        )
        
        # Build dominance cache
        tradeable_players = [player for player, _ in tradeable]
        dominance_cache = PlayerDominanceCache(use_playoff=True)
        dominance_cache.build_dominance_map(tradeable_players)
        
        moves = []
        evaluations_skipped = 0
        evaluations_performed = 0
        
        # Group by my_player for cache efficiency
        from collections import defaultdict
        by_my_player = defaultdict(list)
        for my_p, opp_p, opp_owner in combinations:
            by_my_player[my_p].append((opp_p, opp_owner))
        
        for my_player, opp_options in by_my_player.items():
            # Reset cache for each of our players
            dominance_cache.reset()
            
            for opp_player, opp_owner in opp_options:
                # Skip if dominated
                if dominance_cache.should_skip(opp_player):
                    evaluations_skipped += 1
                    continue
                
                evaluations_performed += 1
                
                # Create proposed roster (always use all_players for trades)
                new_players = [p for p in roster.all_players if p != my_player]
                new_players.append(opp_player)
                
                proposed_roster = Roster(
                    owner=roster.owner,
                    active_players=new_players,
                    il_players=[]
                )
                
                # Calculate playoff metrics first
                metrics = calculator.calculate_proposed_metrics(
                    proposed_roster
                )
                
                playoff_diff = metrics['playoff_prob'] - baseline['playoff_prob']
                
                # Check position constraint
                if metrics['playoff_deficiency'] > baseline['playoff_deficiency']:
                    if playoff_diff < 0:
                        dominance_cache.mark_failed(opp_player)
                    continue

                season_diff = metrics['season_prob'] - baseline['season_prob']
                
                if playoff_diff == 0:                    
                    if metrics['season_deficiency'] > baseline['season_deficiency']:
                        if season_diff <= 0:
                            dominance_cache.mark_failed(opp_player)
                        continue
                
                # Only recommend if improves at least one metric
                if playoff_diff > 0 or (playoff_diff == 0 and season_diff > 0):
                    moves.append({
                        'Type': 'TRADE',
                        'Action': f"Trade {my_player.name}",
                        'Player': f"Get {opp_player.name} ({opp_owner})",
                        'Playoff_WinProb': metrics['playoff_prob'],
                        'Playoff_Diff': playoff_diff,
                        'Season_WinProb': metrics.get('season_prob', 0),
                        'Season_Diff': season_diff,
                        'Playoff_Deficiency': metrics['playoff_deficiency'],
                        'Season_Deficiency': metrics.get('season_deficiency', 0),
                        'Value_Delta': opp_player.playoff_value - my_player.playoff_value
                    })
                else:
                    dominance_cache.mark_failed(opp_player)
        
        return {
            'moves': moves,
            'evaluations_performed': evaluations_performed,
            'evaluations_skipped': evaluations_skipped
        }