"""Statistical analysis for fantasy basketball projections."""

import numpy as np
import pandas as pd
from scipy.stats import norm

from core.constants import ALL_CATEGORIES, COUNTING_STATS
from utils.logging_config import get_logger

logger = get_logger(__name__)


class StatisticalAnalyzer:
    """Performs statistical analysis on fantasy basketball projections."""
    
    def __init__(self, active_roster_size: int = 13):
        """
        Initialize statistical analyzer.
        
        Args:
            active_roster_size: Number of active roster spots
        """
        self.active_roster_size = active_roster_size
    
    def calculate_z_scores(
        self,
        df: pd.DataFrame,
        num_teams: int,
        is_playoff_mode: bool = False
    ) -> pd.DataFrame:
        """
        Calculate Z-scores for all fantasy categories.
        
        Z-scores are calculated relative to the league player pool
        (top N players by minutes/value, where N = roster_size × num_teams).
        
        For percentage stats (FG%, FT%), uses impact method:
        Impact = Makes - (Attempts × League_Average_Percentage)
        
        Args:
            df: Projections DataFrame
            num_teams: Number of teams in league
            is_playoff_mode: Whether stats are totals (True) or per-game (False)
            
        Returns:
            DataFrame with added z-score columns and Player_Value
        """
        logger.info(f"Calculating Z-scores for {num_teams}-team league...")
        
        # Define player pool for Z-score calculation
        pool_size = self.active_roster_size * num_teams
        
        # Sort by MPG for per-game, or by existing rank for totals
        if not is_playoff_mode:
            pool = df[df['GP'] > 0].sort_values(
                'MPG', ascending=False
            ).head(pool_size)
        else:
            # For playoff mode, use best available players
            pool = (
                df[df["GP"] > 0]
                .assign(_mpg_x_gp=lambda x: x["MPG"] * x["GP"])
                .sort_values("_mpg_x_gp", ascending=False)
                .head(pool_size)
            )

        logger.info(f"Player pool size: {len(pool)}")
        
        # Calculate Z-scores for counting stats
        for stat in COUNTING_STATS:
            if stat not in df.columns:
                logger.warning(f"Stat '{stat}' not found in DataFrame")
                continue
            
            mean = pool[stat].mean()
            std = pool[stat].std()
            
            if std == 0:
                logger.warning(f"Zero std for {stat}, setting z-scores to 0")
                df[f'z{stat}'] = 0
            else:
                df[f'z{stat}'] = (df[stat] - mean) / std
            
            # Turnovers are bad (invert sign)
            if stat == 'TOV':
                df[f'z{stat}'] *= -1
        
        # Calculate Z-scores for percentage stats using impact method
        self._calculate_fg_impact_zscore(df, pool)
        self._calculate_ft_impact_zscore(df, pool)
        
        # Calculate total player value
        z_columns = [col for col in df.columns if col.startswith('z')]
        df['Player_Value'] = df[z_columns].sum(axis=1)
        df['Rank'] = df['Player_Value'].rank(ascending=False, method='min')
        
        logger.info("Z-scores calculated successfully")
        
        return df
    
    def _calculate_fg_impact_zscore(
        self,
        df: pd.DataFrame,
        pool: pd.DataFrame
    ) -> None:
        """
        Calculate Z-score for FG% using impact method.
        
        Args:
            df: Full DataFrame
            pool: Player pool DataFrame
        """
        if 'FGA' not in df.columns or 'FGM' not in df.columns:
            logger.warning("FGA/FGM columns missing, skipping FG% z-score")
            return
        
        # League average from pool
        total_fgm = pool['FGM'].sum()
        total_fga = pool['FGA'].sum()
        
        if total_fga == 0:
            logger.warning("Zero total FGA in pool")
            df['FG_Impact'] = 0
            df['zFG%'] = 0
            return
        
        league_fg_pct = total_fgm / total_fga
        logger.debug(f"League FG%: {league_fg_pct:.3f}")
        
        # Calculate impact for all players
        df['FG_Impact'] = df['FGM'] - (df['FGA'] * league_fg_pct)
        
        # Z-score based on pool's impact distribution
        pool_impact = df.loc[pool.index, 'FG_Impact']
        mean = pool_impact.mean()
        std = pool_impact.std()
        
        if std == 0:
            df['zFG%'] = 0
        else:
            df['zFG%'] = (df['FG_Impact'] - mean) / std
    
    def _calculate_ft_impact_zscore(
        self,
        df: pd.DataFrame,
        pool: pd.DataFrame
    ) -> None:
        """
        Calculate Z-score for FT% using impact method.
        
        Args:
            df: Full DataFrame
            pool: Player pool DataFrame
        """
        if 'FTA' not in df.columns or 'FTM' not in df.columns:
            logger.warning("FTA/FTM columns missing, skipping FT% z-score")
            return
        
        # League average from pool
        total_ftm = pool['FTM'].sum()
        total_fta = pool['FTA'].sum()
        
        if total_fta == 0:
            logger.warning("Zero total FTA in pool")
            df['FT_Impact'] = 0
            df['zFT%'] = 0
            return
        
        league_ft_pct = total_ftm / total_fta
        logger.debug(f"League FT%: {league_ft_pct:.3f}")
        
        # Calculate impact for all players
        df['FT_Impact'] = df['FTM'] - (df['FTA'] * league_ft_pct)
        
        # Z-score based on pool's impact distribution
        pool_impact = df.loc[pool.index, 'FT_Impact']
        mean = pool_impact.mean()
        std = pool_impact.std()
        
        if std == 0:
            df['zFT%'] = 0
        else:
            df['zFT%'] = (df['FT_Impact'] - mean) / std
    
    def simulate_league_context(
        self,
        df: pd.DataFrame,
        num_teams: int,
        num_simulations: int = 5000
    ) -> dict[str, float]:
        """
        Simulate league context to get category standard deviations.
        
        Runs Monte Carlo simulation by randomly drafting teams and
        calculating their total stats to establish league variance.
        
        Args:
            df: Player projections
            num_teams: Number of teams in league
            num_simulations: Number of random teams to simulate
            
        Returns:
            Dict mapping category names to standard deviations
        """
        logger.info(
            f"Simulating league context with {num_simulations} iterations..."
        )
        
        pool_size = self.active_roster_size * num_teams
        pool = df.sort_values('Player_Value', ascending=False).head(pool_size)
        
        if len(pool) < self.active_roster_size:
            logger.warning(
                f"Insufficient players for simulation: {len(pool)} < "
                f"{self.active_roster_size}"
            )
            # Return default scaling
            return {cat: 1.0 for cat in ALL_CATEGORIES}
        
        player_pool = pool.to_dict('records')
        
        # Collect simulated team stats
        sim_results = {cat: [] for cat in ALL_CATEGORIES}
        rng = np.random.default_rng()
        
        for _ in range(num_simulations):
            # Draft random team
            indices = rng.choice(
                len(player_pool),
                size=self.active_roster_size,
                replace=False
            )

            team_players = [player_pool[i] for i in indices]
            
            # Aggregate team totals
            team_stats = self._aggregate_team_stats(list(team_players))
            
            for cat in ALL_CATEGORIES:
                sim_results[cat].append(team_stats[cat])
        
        # Calculate standard deviations
        scaling = {
            cat: float(np.std(sim_results[cat]))
            for cat in ALL_CATEGORIES
        }
        
        # Avoid division by zero
        for cat in scaling:
            if scaling[cat] == 0 or not np.isfinite(scaling[cat]):
                logger.warning(f"Invalid scaling for {cat}, setting to 1.0")
                scaling[cat] = 1.0
        
        logger.info("League context simulation complete")
        return scaling
    
    def _aggregate_team_stats(
        self,
        players: list[dict]
    ) -> dict[str, float]:
        """
        Aggregate stats for a team of players.
        
        Args:
            players: List of player dictionaries
            
        Returns:
            Dict with totals for all categories
        """
        totals = {
            'FGM': 0.0,
            'FGA': 0.0,
            'FTM': 0.0,
            'FTA': 0.0,
            **{cat: 0.0 for cat in COUNTING_STATS}
        }
        
        for player in players:
            for key in totals:
                totals[key] += float(player.get(key, 0.0))
        
        # Calculate percentages
        totals['FG%'] = (
            totals['FGM'] / totals['FGA'] if totals['FGA'] > 0 else 0.0
        )
        totals['FT%'] = (
            totals['FTM'] / totals['FTA'] if totals['FTA'] > 0 else 0.0
        )
        
        return totals
    
    def calculate_matchup_probability(
        self,
        my_stats: dict[str, float],
        opponent_stats: dict[str, float],
        scaling: dict[str, float]
    ) -> tuple[float, list[dict]]:
        """
        Calculate win probability for a single matchup.
        
        Uses normal distribution to estimate category win probabilities,
        then dynamic programming to calculate overall win probability
        (winning 5+ of 9 categories).
        
        Args:
            my_stats: My team's category totals
            opponent_stats: Opponent's category totals
            scaling: Category standard deviations from league context
            
        Returns:
            Tuple of (overall_win_probability, category_details)
        """
        category_details = []
        category_win_probs = []
        
        for cat in ALL_CATEGORIES:
            my_val = float(my_stats.get(cat, 0))
            opp_val = float(opponent_stats.get(cat, 0))
            diff = my_val - opp_val
            
            # Get scaling factor
            scale = scaling.get(cat, 1.0)
            if scale == 0:
                scale = 1.0
            
            z_score = diff / scale
            
            # Invert for turnovers (lower is better)
            if cat == 'TOV':
                z_score = -z_score
            
            # Normal CDF gives probability of winning this category
            win_prob = float(norm.cdf(z_score))
            category_win_probs.append(win_prob)
            
            category_details.append({
                'Cat': cat,
                'My Stats': my_val,
                'Opp Stats': opp_val,
                'Diff': diff,
                'Win %': win_prob
            })
        
        # Dynamic programming to calculate overall win probability
        # dp[k] = probability of winning exactly k categories
        dp = [0.0] * 10
        dp[0] = 1.0
        
        for prob in category_win_probs:
            new_dp = [0.0] * 10
            for k in range(10):
                # Lose this category
                new_dp[k] += dp[k] * (1 - prob)
                # Win this category
                if k + 1 < 10:
                    new_dp[k + 1] += dp[k] * prob
            dp = new_dp
        
        # Win matchup if winning 5+ categories
        overall_prob = sum(dp[5:])
        
        return overall_prob, category_details
    
    def calculate_average_win_probability(
        self,
        my_stats: dict[str, float],
        opponent_stats_list: list[dict[str, float]],
        scaling: dict[str, float],
        excluded_indices: set[int]
    ) -> float:
        """
        Calculate average win probability across multiple opponents.
        
        Args:
            my_stats: My team's stats
            opponent_stats_list: List of opponent stat dictionaries
            scaling: League context scaling factors
            excluded_indices: Set of opponent indices to exclude from calculation
            
        Returns:
            Average win probability
        """
        if not opponent_stats_list:
            return 0.0
        
        # Filter out excluded opponents
        if excluded_indices:
            valid_opponents = [
                opp_stats for i, opp_stats in enumerate(opponent_stats_list)
                if i not in excluded_indices
            ]
        else:
            valid_opponents = opponent_stats_list

        if not valid_opponents:
            logger.warning("No valid opponents after filtering, returning 0.0")
            return 0.0
        
        probabilities = [
            self.calculate_matchup_probability(my_stats, opp_stats, scaling)[0]
            for opp_stats in valid_opponents
        ]
        
        return sum(probabilities) / len(probabilities)