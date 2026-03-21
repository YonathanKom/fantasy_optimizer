"""NBA schedule data fetcher."""

import datetime
from typing import Any

import pandas as pd

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class NBAScheduleFetcher(DataFrameFetcher):
    """Fetches and processes NBA schedule data from official API."""
    
    def __init__(self, settings: AppSettings):
        """
        Initialize schedule fetcher.
        
        Args:
            settings: Application settings
        """
        super().__init__(settings)
        self.season_start = settings.season_start_date
    
    def fetch(self) -> pd.DataFrame:
        """
        Fetch NBA schedule and return as DataFrame.
        
        Returns:
            DataFrame with columns: Team, Week, Games_Count
            
        Raises:
            DataFetchError: If fetching or processing fails
        """
        logger.info("Fetching NBA schedule from CDN...")
        
        try:
            json_data = self.fetch_json(self.settings.NBA_SCHEDULE_URL)
            schedule_df = self._process_schedule_json(json_data)
            logger.info(f"Processed schedule for {schedule_df['Team'].nunique()} teams")
            return schedule_df
            
        except Exception as e:
            raise DataFetchError(f"Failed to fetch NBA schedule: {e}")
    
    def _process_schedule_json(self, json_data: dict[str, Any]) -> pd.DataFrame:
        """
        Process raw schedule JSON into aggregated games-per-week DataFrame.
        
        Args:
            json_data: Raw JSON response from NBA API
            
        Returns:
            DataFrame with Team, Week, Games_Count columns
        """
        games = json_data.get('leagueSchedule', {}).get('gameDates', [])
        
        if not games:
            raise DataFetchError("No games found in schedule data")
        
        schedule_games: list[dict] = []
        team_game_counter: dict[str, int] = {}
        today = datetime.date.today()
        
        for date_entry in games:
            game_date_str = date_entry.get('gameDate')
            if not game_date_str:
                continue
            
            # Parse date (format: "MM/DD/YYYY HH:MM:SS")
            try:
                date_str = game_date_str.split()[0]
                game_date = datetime.datetime.strptime(
                    date_str, "%m/%d/%Y"
                ).date()
            except (ValueError, IndexError) as e:
                logger.debug(f"Could not parse date '{game_date_str}': {e}")
                continue
            
            # Skip preseason games
            if game_date < max(self.season_start, today):
                continue
            
            # Calculate fantasy week number
            days_since_start = (game_date - self.season_start).days
            week_number = (days_since_start // 7) + 1
            
            # Count games for each team
            for game in date_entry.get('games', []):
                home_team = game.get('homeTeam', {}).get('teamTricode')
                away_team = game.get('awayTeam', {}).get('teamTricode')
                
                if not home_team or not away_team:
                    continue
                
                for team in [home_team, away_team]:
                    if team not in team_game_counter:
                        team_game_counter[team] = 0
                    team_game_counter[team] += 1
                    
                    schedule_games.append({
                        'Team': team,
                        'Week': week_number,
                        'Game_Date': game_date,
                        'Game_Number': team_game_counter[team]
                    })
        
        # Convert to DataFrame
        if not schedule_games:
            raise DataFetchError("No games processed from schedule")
        
        df = pd.DataFrame(schedule_games)
        df = df.sort_values(['Team', 'Game_Date']).reset_index(drop=True)
        
        return df
    
    def fetch_and_save(self, output_path: str | None = None) -> pd.DataFrame:
        """
        Fetch schedule and save to CSV.
        
        Args:
            output_path: Optional custom output path
            
        Returns:
            Schedule DataFrame
        """
        from utils.file_io import save_csv
        
        df = self.fetch()
        
        if output_path is None:
            output_path = str(self.settings.schedule_file)
        
        save_csv(df, output_path)
        return df