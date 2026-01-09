"""Abstract base class for data fetchers."""

from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config.settings import AppSettings
from core.exceptions import DataFetchError
from utils.logging_config import get_logger

T = TypeVar('T')

logger = get_logger(__name__)


class BaseFetcher(ABC, Generic[T]):
    """Base class for all data fetchers."""
    
    def __init__(self, settings: AppSettings):
        """
        Initialize fetcher.
        
        Args:
            settings: Application settings
        """
        self.settings = settings
        self.session = self._create_session()
    
    def _create_session(self) -> requests.Session:
        """
        Create a requests session with retry logic.
        
        Returns:
            Configured session
        """
        session = requests.Session()
        
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS"]
        )
        
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        
        # Set default headers
        session.headers.update(self.settings.get_http_headers())
        
        return session
    
    @abstractmethod
    def fetch(self) -> T:
        """
        Fetch data from source.
        
        Returns:
            Fetched data
            
        Raises:
            DataFetchError: If fetching fails
        """
        pass
    
    def fetch_json(self, url: str, **kwargs) -> dict[str, Any]:
        """
        Fetch JSON data from URL.
        
        Args:
            url: URL to fetch from
            **kwargs: Additional arguments for requests.get
            
        Returns:
            Parsed JSON data
            
        Raises:
            DataFetchError: If request fails
        """
        try:
            logger.debug(f"Fetching JSON from {url}")
            response = self.session.get(url, timeout=30, **kwargs)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            raise DataFetchError(f"Failed to fetch from {url}: {e}")
    
    def fetch_html(self, url: str, **kwargs) -> str:
        """
        Fetch HTML content from URL.
        
        Args:
            url: URL to fetch from
            **kwargs: Additional arguments for requests.get
            
        Returns:
            HTML content
            
        Raises:
            DataFetchError: If request fails
        """
        try:
            logger.debug(f"Fetching HTML from {url}")
            response = self.session.get(url, timeout=30, **kwargs)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            raise DataFetchError(f"Failed to fetch from {url}: {e}")
    
    def __enter__(self):
        """Context manager entry."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.session.close()


class DataFrameFetcher(BaseFetcher[pd.DataFrame]):
    """Base class for fetchers that return DataFrames."""
    
    @abstractmethod
    def fetch(self) -> pd.DataFrame:
        """Fetch data and return as DataFrame."""
        pass