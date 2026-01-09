"""FantasyPros MPG data fetcher."""

import pandas as pd
from bs4 import BeautifulSoup
from typing import Any

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class FantasyProsMPGFetcher(DataFrameFetcher):
    """Fetches minutes-per-game projections from FantasyPros."""
    
    def __init__(self, settings: AppSettings):
        """
        Initialize FantasyPros fetcher.
        
        Args:
            settings: Application settings
        """
        super().__init__(settings)
    
    def fetch(self) -> pd.DataFrame:
        """
        Fetch MPG data by parsing FantasyPros HTML table.
        
        Returns:
            DataFrame with columns: Player, MPG
            
        Raises:
            DataFetchError: If fetching or parsing fails
        """
        logger.info("Fetching MPG projections from FantasyPros...")
        
        try:
            html_content = self.fetch_html(self.settings.FANTASYPROS_URL)
            soup = BeautifulSoup(html_content, 'html.parser')
            
            player_data = self._parse_table(soup)
            
            if not player_data:
                raise DataFetchError("No player data extracted from table")
            
            df = pd.DataFrame(player_data)
            
            # Deduplicate, keeping highest MPG
            df = df.sort_values('MPG', ascending=False)
            df = df.drop_duplicates('Player', keep='first').reset_index(drop=True)
            
            logger.info(f"Fetched MPG data for {len(df)} players")
            return df
            
        except DataFetchError:
            raise
        except Exception as e:
            raise DataFetchError(f"Failed to fetch FantasyPros data: {e}")
    
    def _parse_table(self, soup: BeautifulSoup) -> list[dict[str, Any]]:
        """
        Extract player data from HTML table.
        
        Args:
            soup: BeautifulSoup object of page HTML
            
        Returns:
            List of player dictionaries with Player and MPG
        """
        table = soup.find('table', {'id': 'data'})
        if not table:
            logger.error("Could not find data table on page")
            return []
        
        # Parse headers
        thead = table.find('thead')
        if not thead:
            logger.error("Table missing thead element")
            return []
        
        header_rows = thead.find_all('tr')
        if not header_rows:
            logger.error("No header rows found")
            return []
        
        # Get column headers from last header row
        headers = [
            th.get_text(strip=True).lower()
            for th in header_rows[-1].find_all(['th', 'td'])
        ]
        
        # Find required column indices
        player_idx = self._find_column_index(headers, 'player')
        min_idx = self._find_column_index(headers, 'min')
        
        if player_idx == -1 or min_idx == -1:
            logger.error(f"Could not find required columns. Headers: {headers}")
            return []
        
        # Parse data rows
        player_data = []
        tbody = table.find('tbody')
        rows = tbody.find_all('tr') if tbody else table.find_all('tr')[1:]
        
        for row in rows:
            cols = row.find_all('td')
            
            if len(cols) <= max(player_idx, min_idx):
                continue
            
            # Extract player name
            name_cell = cols[player_idx]
            a_tag = name_cell.find('a')
            raw_name = (
                a_tag.get_text(strip=True) 
                if a_tag 
                else name_cell.get_text(strip=True)
            )
            
            # Remove team info in parentheses
            player_name = raw_name.split('(')[0].strip()
            
            # Extract MPG
            mpg_text = cols[min_idx].get_text(strip=True)
            try:
                mpg_val = float(mpg_text)
            except ValueError:
                logger.debug(f"Could not parse MPG '{mpg_text}' for {player_name}")
                continue
            
            if mpg_val > 0:
                player_data.append({
                    'Player': player_name,
                    'MPG': mpg_val
                })
        
        return player_data
    
    def _find_column_index(self, headers: list[str], search_term: str) -> int:
        """
        Find the index of a column by searching for a term.
        
        Args:
            headers: List of header strings
            search_term: Term to search for
            
        Returns:
            Index of matching column, or -1 if not found
        """
        for i, header in enumerate(headers):
            if search_term in header:
                return i
        return -1