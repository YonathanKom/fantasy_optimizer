"""Metrics calculator for roster evaluations."""

from typing import Any

from config.league_presets import LeagueConfig
from models.roster import Roster
from optimization.roster_manager import RosterManager
from services.statistical_analyzer import StatisticalAnalyzer
from optimization.position_analyzer import PositionAnalyzer
from utils.logging_config import get_logger

logger = get_logger(__name__)


class MetricsCalculator:
    """
    Calculates win probability and position metrics for rosters.
    
    Uses pre-computed deficiency maps for fast position analysis.
    """
    
    def __init__(
        self,
        league_config: LeagueConfig,
        opp_playoff_stats: list[dict[str, float]],
        opp_season_stats: list[dict[str, float]],
        playoff_scaling: dict[str, float],
        season_scaling: dict[str, float],
        excluded_matchup_indices: set[int]
    ):
        """
        Initialize the metrics calculator.
        
        Args:
            league_config: League configuration
            opp_playoff_stats: Opponent playoff statistics
            opp_season_stats: Opponent season statistics
            playoff_scaling: Playoff scaling factors
            season_scaling: Season scaling factors
            excluded_matchup_indices: Set of opponent indices to exclude from matchup calculations
        """
        self.config = league_config
        self.opp_playoff_stats = opp_playoff_stats
        self.opp_season_stats = opp_season_stats
        self.playoff_scaling = playoff_scaling
        self.season_scaling = season_scaling
        self.excluded_matchup_indices = excluded_matchup_indices
        
        self.position_analyzer = PositionAnalyzer(league_config)
        self.roster_manager = RosterManager(league_config.active_roster_size)
        self.stat_analyzer = StatisticalAnalyzer(league_config.active_roster_size)
    
    def calculate_proposed_metrics(
        self,
        proposed_roster: Roster
    ) -> dict[str, Any]:
        """
        Calculate metrics for a proposed roster change.
        
        Args:
            proposed_roster: The proposed roster after changes
            skip_season: If True, skip season calculations for efficiency
            
        Returns:
            Dictionary with playoff/season probabilities and deficiencies
        """
        # Playoff metrics
        playoff_stats, playoff_lineup = self.roster_manager.get_optimal_lineup_stats(
            proposed_roster.all_players,
            limit_to_active=True,
            use_playoff=True,
            opponent_stats_list=self.opp_playoff_stats,
            scaling=self.playoff_scaling,
            stat_analyzer=self.stat_analyzer
        )
        
        playoff_prob = self.stat_analyzer.calculate_average_win_probability(
            playoff_stats, 
            self.opp_playoff_stats, 
            self.playoff_scaling,
            excluded_indices=self.excluded_matchup_indices
        )
        
        # Use pre-computed deficiency
        playoff_deficiency = self._get_deficiency(playoff_lineup)
        
        season_stats, season_lineup = self.roster_manager.get_optimal_lineup_stats(
            proposed_roster.all_players,
            limit_to_active=True,
            use_playoff=False,
            opponent_stats_list=self.opp_season_stats,
            scaling=self.season_scaling,
            stat_analyzer=self.stat_analyzer
        )
        
        season_prob = self.stat_analyzer.calculate_average_win_probability(
            season_stats, 
            self.opp_season_stats, 
            self.season_scaling,
            excluded_indices=self.excluded_matchup_indices
        )
        
        season_deficiency = self._get_deficiency(season_lineup)
        
        return {
            'playoff_prob': playoff_prob,
            'season_prob': season_prob,
            'playoff_deficiency': playoff_deficiency,
            'season_deficiency': season_deficiency
        }
    
    def _get_deficiency(self, lineup: list) -> int:
        """Get deficiency using position analyzer."""
        return self.position_analyzer.calculate_deficiency(lineup, lineup_size=10)