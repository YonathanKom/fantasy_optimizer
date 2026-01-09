"""Yahoo Fantasy player data scraper with parallel fetching."""

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import pandas as pd
from bs4 import BeautifulSoup

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class YahooFantasyScraper(DataFrameFetcher):
    """Scrapes Yahoo Fantasy player data with parallel requests."""
    
    # Players per page on Yahoo
    PLAYERS_PER_PAGE = 25
    
    # Estimated total pages to fetch
    ESTIMATED_PAGES = 35  # Covers up to 875 players
    
    def __init__(self, settings: AppSettings):
        """
        Initialize Yahoo scraper.
        
        Args:
            settings: Application settings
        """
        super().__init__(settings)
        
        # Auto-detect optimal workers
        cpu_count = os.cpu_count() or 4
        self.max_workers = cpu_count * 2
    
    def fetch(self) -> pd.DataFrame:
        """
        Scrape Yahoo Fantasy data in parallel.
        
        Returns:
            DataFrame with comprehensive player stats
            
        Raises:
            DataFetchError: If scraping fails
        """
        logger.info(
            f"Fetching Yahoo Fantasy data with {self.max_workers} workers..."
        )
        
        try:
            # Generate page offsets
            offsets = [
                i * self.PLAYERS_PER_PAGE 
                for i in range(self.ESTIMATED_PAGES)
            ]
            
            # Parallel fetch all pages
            all_players = self._fetch_all_pages(offsets)
            
            if not all_players:
                raise DataFetchError("No players found in Yahoo data")
            
            # Create DataFrame
            df = pd.DataFrame(all_players)
            df['current_rank'] = pd.to_numeric(df['current_rank'], errors='coerce')
            df.sort_values('current_rank', inplace=True)
            
            # Remove duplicates
            if 'player_id' in df.columns:
                df = df.drop_duplicates(subset=['player_id'], keep='first')
            else:
                df = df.drop_duplicates(subset=['name'], keep='first')
            
            df = df.reset_index(drop=True)
            
            logger.info(f"Scraped {len(df)} players from Yahoo Fantasy")
            return df
            
        except DataFetchError:
            raise
        except Exception as e:
            raise DataFetchError(f"Failed to scrape Yahoo data: {e}")
    
    def _fetch_all_pages(self, offsets: list[int]) -> list[dict]:
        """
        Fetch all pages in parallel using ThreadPoolExecutor.
        
        Args:
            offsets: List of page offsets
            
        Returns:
            List of all player dictionaries
        """
        all_players = []
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all page requests
            future_to_offset = {
                executor.submit(self._fetch_page, offset): offset
                for offset in offsets
            }
            
            # Collect results as they complete
            completed = 0
            for future in as_completed(future_to_offset):
                offset = future_to_offset[future]
                try:
                    players = future.result()
                    if players:
                        all_players.extend(players)
                except Exception as e:
                    logger.debug(f"Page at offset {offset} failed: {e}")
                
                completed += 1
                if completed % 10 == 0:
                    logger.info(
                        f"Progress: {completed}/{len(offsets)} pages "
                        f"({len(all_players)} players)"
                    )
        
        return all_players
    
    def _fetch_page(self, offset: int) -> list[dict]:
        """
        Fetch a single page of players.
        
        Args:
            offset: Player offset (0, 25, 50, etc.)
            
        Returns:
            List of player dictionaries, empty if page is empty
        """
        url = re.sub(r'count=\d+', f'count={offset}', self.settings.YAHOO_URL)
        
        try:
            html_content = self.fetch_html(url)
            soup = BeautifulSoup(html_content, 'html.parser')
            
            player_rows = self._extract_player_rows(soup)
            if not player_rows:
                return []
            
            players = []
            for row in player_rows:
                player_data = self._parse_player_row(row)
                if player_data:
                    players.append(player_data)
            
            return players
            
        except Exception as e:
            logger.debug(f"Failed to fetch page at offset {offset}: {e}")
            return []
    
    def _extract_player_rows(self, soup: BeautifulSoup) -> list:
        """Extract table rows containing player data."""
        all_rows = soup.find_all('tr')
        return [row for row in all_rows if row.find('td', class_='player')]
    
    def _parse_player_row(self, row) -> Optional[dict]:
        """
        Parse a single player row from Yahoo table.
        
        Args:
            row: BeautifulSoup table row element
            
        Returns:
            Player data dictionary or None if parsing fails
        """
        try:
            player_data = {}
            player_cell = row.find('td', class_='player')
            
            if not player_cell:
                return None
            
            # Extract name and ID
            name_link = player_cell.find('a', class_='name')
            if name_link:
                player_data['name'] = name_link.get('title', '').strip()
                player_data['player_id'] = name_link.get('data-ys-playerid', '')
            else:
                return None
            
            # Extract injury status
            injury_span = player_cell.find('span', class_='ysf-player-status')
            player_data['injury_status'] = (
                "INJ" if injury_span and injury_span.get_text(strip=True) == "INJ"
                else ""
            )
            
            # Extract team and position
            detail_span = player_cell.select_one('span[class="Fz-xxs"]')
            if detail_span:
                parts = detail_span.text.strip().split(' - ')
                if len(parts) == 2:
                    player_data['team'] = parts[0]
                    player_data['position'] = parts[1]
            
            # Extract statistics
            self._extract_stats(row, player_data)
            
            return player_data
            
        except Exception as e:
            logger.debug(f"Failed to parse player row: {e}")
            return None
    
    def _extract_stats(self, row, player_data: dict) -> None:
        """
        Extract statistical columns from table row.
        
        Args:
            row: BeautifulSoup table row
            player_data: Dictionary to populate with stats
        """
        stat_mapping = {
            3: 'opponent',
            4: 'roster_status',
            5: 'gp',
            6: 'pre_season_rank',
            7: 'current_rank',
            8: 'rostered_pct',
            9: 'mpg',
            10: 'fgm_fga',
            11: 'fg_pct',
            12: 'ftm_fta',
            13: 'ft_pct',
            14: 'three_pm',
            15: 'pts',
            16: 'reb',
            17: 'ast',
            18: 'stl',
            19: 'blk'
        }
        
        stat_cells = row.find_all('td')
        col_idx = 0
        
        for cell in stat_cells:
            if 'player' in cell.get('class', []):
                col_idx += 1
                continue
            
            if col_idx in stat_mapping:
                player_data[stat_mapping[col_idx]] = cell.get_text(strip=True)
            
            col_idx += 1
    
    def scrape_and_save(self, output_path: str | None = None) -> pd.DataFrame:
        """
        Scrape Yahoo data and save to CSV.
        
        Args:
            output_path: Optional custom output path
            
        Returns:
            Player DataFrame
        """
        from utils.file_io import save_csv
        
        df = self.fetch()
        
        if output_path is None:
            output_path = str(self.settings.yahoo_file)
        
        save_csv(df, output_path)
        return df