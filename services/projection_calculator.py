"""Statistical projection calculations and data merging."""

import pandas as pd

from config.settings import AppSettings
from utils.logging_config import get_logger

logger = get_logger(__name__)


class ProjectionCalculator:
    """Calculates fantasy projections from multiple data sources."""
    
    def __init__(self, settings: AppSettings):
        """
        Initialize projection calculator.
        
        Args:
            settings: Application settings
        """
        self.settings = settings
    
    def merge_data_sources(
        self,
        yahoo_df: pd.DataFrame,
        mpg_df: pd.DataFrame,
        daily_df: pd.DataFrame,
        talent_df: pd.DataFrame,
        ninecat_df: pd.DataFrame,
        espn_injuries_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Merge all data sources and calculate final projections.
        
        Process:
        1. Merge Yahoo roster with FantasyPros MPG (inner join)
        2. Add 9CAT position data (left join)
        3. Merge DARKO pace from daily projections
        4. Merge DARKO talent stats (per-100 possessions)
        5. Calculate per-game projections
        
        Args:
            yahoo_df: Base player roster with GP
            mpg_df: Minutes per game projections
            daily_df: DARKO daily projections (pace)
            talent_df: DARKO talent ratings (per-100 stats)
            ninecat_df: Position data from 9CAT API
            
        Returns:
            DataFrame with complete projections
        """
        logger.info("Merging data sources...")
        
        # Step 1: Merge Yahoo with MPG (need both)
        base_df = pd.merge(
            yahoo_df,
            mpg_df[['Player_Clean', 'MPG']],
            on='Player_Clean',
            how='inner'
        )
        
        logger.info(f"After MPG merge: {len(base_df)} players")
        
        # Filter to active players only
        base_df = base_df[
            (base_df['GP'] > 0) & (base_df['MPG'] > 0)
        ].copy()
        
        logger.info(f"Active players (GP>0, MPG>0): {len(base_df)}")
        
        # Step 2: Add 9CAT positions (optional)
        if not ninecat_df.empty:
            base_df = pd.merge(
                base_df,
                ninecat_df[['Player_Clean', '9Cat_Pos', '9Cat_Rank']],
                on='Player_Clean',
                how='left'
            )
            base_df['9Cat_Pos'] = base_df['9Cat_Pos'].fillna('')
            base_df['9Cat_Rank'] = base_df['9Cat_Rank'].fillna('')
        else:
            base_df['9Cat_Pos'] = ''
            base_df['9Cat_Rank'] = ''
        
        # Step 3: Merge DARKO pace
        merged_df = pd.merge(
            base_df,
            daily_df[['Player_Clean', 'Pace']],
            on='Player_Clean',
            how='left'
        )
        merged_df['Pace'] = merged_df['Pace'].fillna(100.0)
        
        # Step 4: Merge DARKO talent stats
        talent_cols = [
            col for col in talent_df.columns 
            if col not in ['Player']
        ]
        final_df = pd.merge(
            merged_df,
            talent_df[talent_cols],
            on='Player_Clean',
            how='inner'
        )

        if not espn_injuries_df.empty:
            final_df = final_df.merge(
                espn_injuries_df[['Player_Clean', 'Return_Date']],
                on='Player_Clean',
                how='left'
            )
        
        logger.info(f"After DARKO merge: {len(final_df)} players")
        
        # Step 5: Calculate per-game projections
        self.calculate_per_game_projections(final_df)
        
        return final_df
    
    def calculate_per_game_projections(self, df: pd.DataFrame) -> None:
        """
        Calculate per-game fantasy statistics in-place.
        
        Formula:
        - Total_Possessions = Pace × (MPG / 48)
        - Stat_Per_Game = (Stat_Per_100 / 100) × Total_Possessions
        
        Args:
            df: DataFrame with DARKO per-100 stats and MPG
        """
        logger.info("Calculating per-game projections...")
        
        # Calculate possession factor
        df['Total_Poss'] = df['Pace'] * (df['MPG'] / 48.0)
        factor = df['Total_Poss'] / 100.0
        
        # Three-point stats
        df['3PM'] = df['FG3A/100'] * df['FG3%'] * factor
        df['3PA'] = df['FG3A/100'] * factor
        
        # Two-point stats
        df['2PM'] = (df['FGA/100'] - df['FG3A/100']) * df['FG2%'] * factor
        
        # Field goal totals
        df['FGM'] = df['3PM'] + df['2PM']
        df['FGA'] = df['3PA'] + ((df['FGA/100'] - df['FG3A/100']) * factor)
        
        # Handle division by zero
        df['FG%_Proj'] = df.apply(
            lambda row: row['FGM'] / row['FGA'] if row['FGA'] > 0 else 0,
            axis=1
        )
        
        # Free throw stats
        df['FTM'] = df['FTA/100'] * df['FT%'] * factor
        df['FTA'] = df['FTA/100'] * factor
        
        df['FT%_Proj'] = df.apply(
            lambda row: row['FTM'] / row['FTA'] if row['FTA'] > 0 else 0,
            axis=1
        )
        
        # Points calculation
        df['PTS'] = (3 * df['3PM']) + (2 * df['2PM']) + df['FTM']
        
        # Counting stats
        for stat in ['REB', 'AST', 'STL', 'BLK', 'TOV']:
            df[stat] = df[f'{stat}/100'] * factor
        
        logger.info("Per-game projections calculated")
    
    def apply_playoff_adjustments(
        self,
        df: pd.DataFrame,
        team_schedule: dict[str, dict[int, int]],
        playoff_weeks: tuple[int, ...]
    ) -> None:
        """
        Convert per-game projections to playoff totals in-place.
        
        Playoff GP = min(GP_Remaining - Post_Playoff_Games, Games_During_Playoffs)
        
        Args:
            df: Projections DataFrame (modified in-place)
            team_schedule: {Team: {Week: Games_Count}}
            playoff_weeks: Tuple of playoff week numbers
        """
        logger.info(f"Applying playoff adjustments for weeks {playoff_weeks}")
        
        if 'Team' not in df.columns:
            logger.warning("Cannot apply adjustments: 'Team' column missing")
            return
        
        # Calculate playoff games for each player
        df['Playoff_GP'] = df.apply(
            lambda row: self._calculate_playoff_gp(
                row, team_schedule, playoff_weeks
            ),
            axis=1
        )
        
        # Stats to convert to totals
        stat_cols = [
            '3PM', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'TOV',
            'FGA', 'FTA', 'FGM', 'FTM'
        ]
        
        # Ensure FGM/FTM exist
        if 'FGM' not in df.columns and 'FG%' in df.columns:
            df['FGM'] = df['FGA'] * df['FG%']
        if 'FTM' not in df.columns and 'FT%' in df.columns:
            df['FTM'] = df['FTA'] * df['FT%']
        
        # Store original GP and update
        df['GP_Original'] = df['GP']

        # Scale stats by playoff games
        self._convert_to_totals(df, gp_column='Playoff_GP')
        
        logger.info(f"Stats converted to playoff totals")
    
    def _calculate_playoff_gp(
        self,
        row: pd.Series,
        team_schedule: dict[str, dict[int, int]],
        playoff_weeks: tuple[int, ...]
    ) -> float:
        """
        Calculate playoff games for a single player.
        
        Args:
            row: Player data row
            team_schedule: Team schedule dictionary
            playoff_weeks: Playoff week numbers
            
        Returns:
            Number of games player will play during playoffs
        """
        team = row.get('Team')
        gp_remaining = row.get('GP', 0)
        status = row.get('Status', '')
        
        # Handle missing team data
        if pd.isna(team) or team not in team_schedule:
            return 0
        
        schedule = team_schedule[team]
        
        # Count games during playoff weeks
        games_during_playoffs = sum(
            schedule.get(week, 0) for week in playoff_weeks
        )
        
        total_games = sum(schedule.values())
        
        # Count games after playoffs
        last_playoff_week = max(playoff_weeks)
        games_after_playoffs = sum(
            count for week, count in schedule.items()
            if week > last_playoff_week
        )
        
        # Calculate available games budget
        ratio_gp = games_during_playoffs * gp_remaining / total_games
        relevant_gp = max(0, gp_remaining - games_after_playoffs) if status == 'INJ' else ratio_gp
        result_gp = min(relevant_gp, games_during_playoffs)
        
        # Player can't exceed either limit
        return result_gp
    
    def apply_season_adjustments(
        self,
        df: pd.DataFrame,
        team_schedule: dict[str, dict[int, int]],
        playoff_weeks: tuple[int, ...]
    ) -> None:
        """Calculate totals from now until the end of the playoffs."""
        logger.info("Applying total remaining season adjustments")
        
        last_week = max(playoff_weeks)
        
        # Calculate GP until end of playoffs
        season_gp_and_remaining = df.apply(
            lambda row: self._calculate_season_gp(row, team_schedule, last_week),
            axis=1,
            result_type="expand",
        )

        df[["Season_GP", "Games_Until_End"]] = season_gp_and_remaining
        df["GP_Original"] = df["GP"]

        # Ensure FGM/FTM exist
        if 'FGM' not in df.columns and 'FG%' in df.columns:
            df['FGM'] = df['FGA'] * df['FG%']
        if 'FTM' not in df.columns and 'FT%' in df.columns:
            df['FTM'] = df['FTA'] * df['FT%']
        
        # Reuse the logic to convert per-game to totals (refactored below)
        self._convert_to_totals(df, gp_column='Season_GP')

    def _calculate_season_gp(
        self,
        row: pd.Series,
        team_schedule: dict[str, dict[int, int]],
        end_week: int
    ) -> tuple[int, int]:
        """Return (season_gp, games_until_end)."""
        team = row.get('Team')
        gp_remaining = row.get('GP', 0)
        status = row.get('Status', '')
        
        if pd.isna(team) or team not in team_schedule:
            return 0, 0
            
        schedule = team_schedule[team]
        games_until_end = sum(count for week, count in schedule.items() if week <= end_week)
        games_after_end = sum(
            count for week, count in schedule.items()
            if week > end_week
        )
        total_games = sum(schedule.values())
        
        ratio_gp = gp_remaining * games_until_end / total_games
        season_gp = min(gp_remaining - games_after_end, games_until_end) if status == 'INJ' else ratio_gp

        return season_gp, games_until_end

    def _convert_to_totals(self, df: pd.DataFrame, gp_column: str) -> None:
        """Helper to multiply per-game stats by a GP column."""
        stat_cols = ['3PM', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'TOV', 'FGA', 'FTA', 'FGM', 'FTM']
        
        # Calculate totals
        for col in stat_cols:
            if col in df.columns:
                df[col] = df[col] * df[gp_column]
        
        # Update main GP column
        df['GP'] = df[gp_column]