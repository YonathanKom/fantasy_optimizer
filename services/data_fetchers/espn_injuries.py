"""ESPN injury data fetcher."""

import pandas as pd
from bs4 import BeautifulSoup
from typing import Any

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class ESPNInjuryFetcher(DataFrameFetcher):
    """Fetches injury data including return dates from ESPN."""
    
    def __init__(self, settings: AppSettings):
        super().__init__(settings)
    
    def fetch(self) -> pd.DataFrame:
        """
        Fetch injury data from ESPN.
        
        Returns:
            DataFrame with columns: Player, Status, Return_Date, Comment
        """
        logger.info("Fetching injury data from ESPN...")
        
        try:
            html_content = self.fetch_html(self.settings.ESPN_INJURIES_URL)
            soup = BeautifulSoup(html_content, 'html.parser')
            
            injury_data = self._parse_injuries(soup)
            
            if not injury_data:
                logger.warning("No injury data found")
                return pd.DataFrame(columns=['Player', 'Status', 'Return_Date', 'Comment'])
            
            df = pd.DataFrame(injury_data)
            logger.info(f"Fetched injury data for {len(df)} players")
            return df
            
        except Exception as e:
            raise DataFetchError(f"Failed to fetch ESPN injury data: {e}")
    
    def _parse_injuries(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        """Parse injury table from ESPN page."""
        injury_data = []
        
        # Find all team sections
        team_sections = soup.find_all('div', class_='Table__league-injuries')
        
        for section in team_sections:
            rows = section.find_all('tr')[1:]  # Skip header row
            
            for row in rows:
                cols = row.find_all('td')
                if len(cols) < 4:
                    continue
                
                player_name = cols[0].get_text(strip=True)
                status = cols[3].get_text(strip=True)
                return_date = cols[2].get_text(strip=True)
                comment = cols[4].get_text(strip=True)
                
                injury_data.append({
                    'Player': player_name,
                    'Status': status,
                    'Return_Date': return_date,
                    'Comment': comment
                })
        
        return injury_data