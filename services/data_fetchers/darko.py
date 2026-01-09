"""Selenium-based downloader for DARKO projections."""

import glob
import os
import time
from pathlib import Path
from typing import Optional

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from config.settings import AppSettings
from core.exceptions import DataFetchError
from services.data_fetchers.base import BaseFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)


class DARKODownloader(BaseFetcher[tuple[Path, Path]]):
    """Handles automated downloading of DARKO projection files."""
    
    # File patterns to look for
    DAILY_PATTERN = "DARKO_daily_projections_*.csv"
    TALENT_PATTERN = "DARKO_player_talent_*.csv"
    
    # Download wait timeout
    DOWNLOAD_TIMEOUT = 60
    
    def __init__(self, settings: AppSettings):
        """
        Initialize DARKO downloader.
        
        Args:
            settings: Application settings
        """
        super().__init__(settings)
        self.download_dir = Path.cwd()
    
    def fetch(self) -> tuple[Path, Path]:
        """
        Download DARKO daily and talent projection files.
        
        Returns:
            Tuple of (daily_projections_path, talent_projections_path)
            
        Raises:
            DataFetchError: If download fails
        """
        logger.info("Launching browser for DARKO download...")
        start_time = time.time()
        
        driver = self._create_driver()
        
        try:
            success = self._download_darko_files(driver)
            
            if not success:
                raise DataFetchError("Failed to initiate DARKO downloads")
            
            # Wait for downloads to complete
            self._wait_for_downloads(start_time)
            
            # Get file paths
            daily_file, talent_file = self._get_downloaded_files(start_time)
            
            if not daily_file or not talent_file:
                raise DataFetchError("Could not find downloaded DARKO files")
            
            logger.info("DARKO downloads complete")
            return daily_file, talent_file
            
        finally:
            if driver:
                driver.quit()
    
    def _create_driver(self) -> webdriver.Chrome:
        """
        Create and configure Chrome WebDriver.
        
        Returns:
            Configured Chrome driver
        """
        options = Options()
        
        if self.settings.headless_browser:
            options.add_argument("--headless=new")
        
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--start-maximized")
        options.add_argument("--disable-blink-features=AutomationControlled")
        
        # Configure download preferences
        prefs = {
            "download.default_directory": str(self.download_dir),
            "download.prompt_for_download": False,
            "download.directory_upgrade": True,
            "safebrowsing.enabled": True,
            "profile.default_content_setting_values.automatic_downloads": 1
        }
        options.add_experimental_option("prefs", prefs)
        
        service = Service(ChromeDriverManager().install())
        
        return webdriver.Chrome(service=service, options=options)
    
    def _download_darko_files(self, driver: webdriver.Chrome) -> bool:
        """
        Navigate to DARKO and download projection files.
        
        Args:
            driver: Chrome WebDriver instance
            
        Returns:
            True if downloads initiated successfully
        """
        try:
            logger.info(f"Navigating to {self.settings.DARKO_URL}")
            driver.get(self.settings.DARKO_URL)
            
            wait = WebDriverWait(driver, 20)
            
            # Download talent projections
            logger.info("Downloading talent projections...")
            self._click_tab_and_download(
                driver,
                wait,
                tab_xpath="//a[@data-value='Current Player Skill Projections']",
                button_id="download_talent"
            )
            time.sleep(1)
            
            # Download daily projections
            logger.info("Downloading daily projections...")
            self._click_tab_and_download(
                driver,
                wait,
                tab_xpath="//a[@data-value='Daily Player Per-Game Projections']",
                button_id="download_daily"
            )
            time.sleep(1)
            
            return True
            
        except Exception as e:
            logger.error(f"DARKO download failed: {e}")
            return False
    
    def _click_tab_and_download(
        self,
        driver: webdriver.Chrome,
        wait: WebDriverWait,
        tab_xpath: str,
        button_id: str
    ) -> None:
        """
        Click a tab and then click the download button.
        
        Uses JavaScript execution for reliability.
        
        Args:
            driver: Chrome WebDriver
            wait: WebDriverWait instance
            tab_xpath: XPath to tab element
            button_id: ID of download button
        """
        # Click tab
        tab = wait.until(EC.element_to_be_clickable((By.XPATH, tab_xpath)))
        driver.execute_script("arguments[0].click();", tab)
        
        # Wait for button to be ready and click
        button = wait.until(EC.presence_of_element_located((By.ID, button_id)))
        
        # Wait for button to not be disabled
        wait.until(
            lambda d: (
                (cls := button.get_attribute("class")) is not None
                and "disabled" not in cls
            )
        )
        
        driver.execute_script("arguments[0].click();", button)
    
    def _wait_for_downloads(self, start_time: float) -> None:
        """
        Wait until specific files are present and fully downloaded.
        
        Args:
            start_time: Timestamp when downloads started
        """
        logger.info("Waiting for downloads to complete...")
        
        expected_patterns = [self.DAILY_PATTERN, self.TALENT_PATTERN]
        end_time = time.time() + self.DOWNLOAD_TIMEOUT
        
        while time.time() < end_time:
            # Check for temp files indicating active download
            incomplete = glob.glob(
                str(self.download_dir / "*.crdownload")
            )
            
            # Check if target files exist and are newer than start_time
            valid_files_count = 0
            for pattern in expected_patterns:
                matches = glob.glob(str(self.download_dir / pattern))
                new_matches = [
                    f for f in matches 
                    if os.path.getmtime(f) > start_time
                ]
                if new_matches:
                    valid_files_count += 1
            
            # If all expected files exist and no temp files remain
            if valid_files_count >= len(expected_patterns) and not incomplete:
                logger.info("Downloads completed successfully")
                return
            
            time.sleep(0.5)
        
        logger.warning("Download timeout reached")
    
    def _get_downloaded_files(
        self,
        start_time: float
    ) -> tuple[Optional[Path], Optional[Path]]:
        """
        Find the most recently downloaded DARKO files.
        
        Args:
            start_time: Timestamp to filter files created after
            
        Returns:
            Tuple of (daily_file, talent_file)
        """
        def get_newest_file(pattern: str) -> Optional[Path]:
            """Get newest file matching pattern created after start_time."""
            files = glob.glob(str(self.download_dir / pattern))
            recent_files = [
                f for f in files 
                if os.path.getmtime(f) > start_time
            ]
            if not recent_files:
                return None
            newest = max(recent_files, key=os.path.getctime)
            return Path(newest)
        
        daily_file = get_newest_file(self.DAILY_PATTERN)
        talent_file = get_newest_file(self.TALENT_PATTERN)
        
        if daily_file:
            logger.info(f"Found daily file: {daily_file.name}")
        else:
            logger.error(f"Daily file not found: {self.DAILY_PATTERN}")
        
        if talent_file:
            logger.info(f"Found talent file: {talent_file.name}")
        else:
            logger.error(f"Talent file not found: {self.TALENT_PATTERN}")
        
        return daily_file, talent_file