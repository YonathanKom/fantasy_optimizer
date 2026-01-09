"""Matchup analysis report generation."""

from pathlib import Path

import pandas as pd

from core.constants import ALL_CATEGORIES
from models.roster import Roster
from optimization.roster_manager import RosterManager
from services.statistical_analyzer import StatisticalAnalyzer
from utils.logging_config import get_logger

logger = get_logger(__name__)


class MatchupReporter:
    """Generates detailed matchup analysis reports."""
    
    def __init__(self, active_roster_size: int = 13):
        """
        Initialize matchup reporter.
        
        Args:
            active_roster_size: Number of active roster spots
        """
        self.analyzer = StatisticalAnalyzer(active_roster_size)
        self.roster_manager = RosterManager(active_roster_size)
    
    def generate_report(
        self,
        my_roster: Roster,
        opponents: dict[str, Roster],
        scaling: dict[str, float],
        output_file: Path,
        use_playoff: bool = True
    ) -> None:
        """
        Generate comprehensive matchup analysis report.
        
        Args:
            my_roster: Your roster
            opponents: Dictionary of opponent rosters
            scaling: League context scaling factors
            output_file: Output file path
            use_playoff: Whether to use playoff or season stats
        """
        logger.info(f"Generating matchup report to {output_file}")
        
        # Get all opponent stats first (for optimization)
        opp_stats_list = [
            self.roster_manager.get_optimal_lineup_stats(
                opp.all_players,
                limit_to_active=True,
                use_playoff=use_playoff
            )[0]
            for opp in opponents.values()
        ]
        
        # Calculate my team's optimized stats
        my_stats, my_lineup = self.roster_manager.get_optimal_lineup_stats(
            my_roster.all_players,
            limit_to_active=True,
            use_playoff=use_playoff,
            opponent_stats_list=opp_stats_list,
            scaling=scaling,
            stat_analyzer=self.analyzer
        )
        
        # Process all opponents
        opponent_data = []
        for name, roster in opponents.items():
            opp_stats, opp_lineup = self.roster_manager.get_optimal_lineup_stats(
                roster.all_players,
                limit_to_active=True,
                use_playoff=use_playoff
            )
            
            win_prob, details = self.analyzer.calculate_matchup_probability(
                my_stats, opp_stats, scaling
            )
            
            opponent_data.append({
                'Name': name,
                'Stats': opp_stats,
                'Lineup': [p.name for p in opp_lineup],
                'Prob': win_prob,
                'Details': details
            })
        
        # Sort by difficulty (hardest matchups first)
        opponent_data.sort(key=lambda x: x['Prob'])
        
        # Generate strength analysis
        opp_stats_list = [d['Stats'] for d in opponent_data]
        strength_df = self._analyze_team_strength(
            my_stats, opp_stats_list, scaling
        )
        
        # Write report
        self._write_report(
            output_file,
            my_roster,
            [p.name for p in my_lineup],
            strength_df,
            opponent_data
        )
        
        logger.info("Matchup report generated successfully")
    
    def _analyze_team_strength(
        self,
        my_stats: dict[str, float],
        opponent_stats_list: list[dict[str, float]],
        scaling: dict[str, float]
    ) -> pd.DataFrame:
        """
        Analyze team strength vs league average.
        
        Args:
            my_stats: Your team's stats
            opponent_stats_list: List of opponent stat dictionaries
            scaling: League scaling factors
            
        Returns:
            DataFrame with category-by-category strength ratings
        """
        if not opponent_stats_list:
            return pd.DataFrame()
        
        # Calculate league averages
        avg_stats = {cat: 0.0 for cat in ALL_CATEGORIES}
        count = len(opponent_stats_list)
        
        for opp in opponent_stats_list:
            for cat in ALL_CATEGORIES:
                avg_stats[cat] += opp.get(cat, 0.0)
        
        for cat in avg_stats:
            avg_stats[cat] /= count
        
        # Compare to league average
        strength_data = []
        
        for cat in ALL_CATEGORIES:
            my_val = my_stats.get(cat, 0.0)
            avg_val = avg_stats[cat]
            diff = my_val - avg_val
            
            scale = scaling.get(cat, 1.0)
            if scale == 0:
                scale = 1.0
            
            z_score = diff / scale
            
            # Invert for turnovers
            if cat == 'TOV':
                z_score = -z_score
            
            # Classify strength
            if z_score > 1.5:
                rating = "DOMINANT"
            elif z_score > 0.5:
                rating = "Strong"
            elif z_score < -1.5:
                rating = "PUNTING"
            elif z_score < -0.5:
                rating = "Weak"
            else:
                rating = "Average"
            
            # Format values
            fmt = "{:.3f}" if cat in ['FG%', 'FT%'] else "{:.1f}"
            
            strength_data.append({
                "Cat": cat,
                "My Team": fmt.format(my_val),
                "Lg Avg": fmt.format(avg_val),
                "Z-Score": f"{z_score:.2f}",
                "Rating": rating
            })
        
        return pd.DataFrame(strength_data)
    
    def _write_report(
        self,
        output_file: Path,
        my_roster: Roster,
        my_lineup: list[str],
        strength_df: pd.DataFrame,
        opponent_data: list[dict]
    ) -> None:
        """
        Write complete report to file.
        
        Args:
            output_file: Output path
            my_roster: Your roster
            my_lineup: Names of players in optimal lineup
            strength_df: Team strength DataFrame
            opponent_data: List of opponent analysis dictionaries
        """
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write("=" * 60 + "\n")
            f.write("       FANTASY BASKETBALL MATCHUP ANALYSIS\n")
            f.write("=" * 60 + "\n\n")
            
            # IL and injury warnings
            if my_roster.il_players:
                il_names = [p.name for p in my_roster.il_players]
                f.write(f"IL Players: {', '.join(il_names)}\n\n")
            
            forced_injured = self.roster_manager.identify_forced_active_injured(
                my_roster.active_players
            )
            if forced_injured:
                injured_names = [p.name for p in forced_injured]
                f.write("⚠️  WARNING: IL Overflow! These injured players are ACTIVE:\n")
                f.write(f"  {', '.join(injured_names)}\n\n")
            
            # Team strength section
            f.write("--- TEAM STRENGTH ANALYSIS ---\n")
            f.write(strength_df.to_string(index=False))
            f.write("\n\n")
            
            # Matchup details
            f.write("--- MATCHUP DETAILS ---\n")
            
            for opp in opponent_data:
                f.write(f"\n{'=' * 60}\n")
                f.write(f"VS: {opp['Name']}\n")
                f.write(f"Win Probability: {opp['Prob']:.2%}\n")
                f.write(f"{'=' * 60}\n\n")
                
                # Category breakdown
                f.write("Category Breakdown:\n")
                f.write(
                    f"{'CAT':<10} | {'MY TEAM':<10} | {'OPP':<10} | "
                    f"{'DIFF':<10} | {'WIN %':<10}\n"
                )
                f.write("-" * 65 + "\n")
                
                for detail in opp['Details']:
                    cat = detail['Cat']
                    fmt = "{:.3f}" if cat in ['FG%', 'FT%'] else "{:.1f}"
                    
                    my_val = fmt.format(detail['My Stats'])
                    opp_val = fmt.format(detail['Opp Stats'])
                    diff = fmt.format(detail['Diff'])
                    win_pct = f"{detail['Win %']:.1%}"
                    
                    f.write(
                        f"{cat:<10} | {my_val:<10} | {opp_val:<10} | "
                        f"{diff:<10} | {win_pct:<10}\n"
                    )
                
                # Rosters
                f.write(f"\nMy Lineup ({len(my_lineup)}): {', '.join(my_lineup)}\n")
                f.write(
                    f"Opponent ({len(opp['Lineup'])}): "
                    f"{', '.join(opp['Lineup'])}\n"
                )
        
        logger.info(f"Report saved to {output_file}")