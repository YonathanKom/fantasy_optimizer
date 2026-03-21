"""Central configuration management."""

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import ClassVar

from core.constants import (
    ALIAS_FILE,
    DEFAULT_USER_AGENT,
    IGNORED_MATCHES_FILE,
    MATCHUP_REPORT_FILE,
    MpgSource,
    OUTPUT_FILE,
    SCHEDULE_FILE,
    YAHOO_FILE,
)


@dataclass(frozen=True)
class AppSettings:
    """Application-wide settings."""

    # Directories
    base_dir: Path = field(default_factory=lambda: Path.cwd())
    data_dir: Path = field(default_factory=lambda: Path.cwd() / "data")

    # Authentication
    fantrax_username: str = field(default_factory=lambda: os.getenv("FANTRAX_USER", ""))
    fantrax_password: str = field(default_factory=lambda: os.getenv("FANTRAX_PASS", ""))

    # URLs
    DARKO_URL: ClassVar[str] = "https://www.darko.app/__data.json"
    FANTASYPROS_URL: ClassVar[str] = (
        "https://www.fantasypros.com/nba/projections/avg-ros-overall.php"
    )
    YAHOO_URL: ClassVar[str] = (
        "https://basketball.fantasysports.yahoo.com/nba/237327/players"
        "?&pos=P&sort=AR&sdir=1&status=ALL&eteam=ALL&fteam=NONE"
        "&stat1=S_PSR&jsenabled=1&count=0"
    )
    NBA_SCHEDULE_URL: ClassVar[str] = (
        "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"
    )
    NINECAT_API_URL: ClassVar[str] = "https://api.9cat.co.il/sports/players"
    ESPN_INJURIES_URL: str = "https://www.espn.com/nba/injuries"
    NINECAT_INJURIES_URL: ClassVar[str] = (
        "https://api.9cat.co.il/sports/players/injuries"
    )

    # File paths
    alias_file: Path = field(default_factory=lambda: Path(ALIAS_FILE))
    ignored_matches_file: Path = field(
        default_factory=lambda: Path(IGNORED_MATCHES_FILE)
    )
    yahoo_file: Path = field(default_factory=lambda: Path(YAHOO_FILE))
    schedule_file: Path = field(default_factory=lambda: Path(SCHEDULE_FILE))
    output_file: Path = field(default_factory=lambda: Path(OUTPUT_FILE))
    matchup_report_file: Path = field(default_factory=lambda: Path(MATCHUP_REPORT_FILE))

    # Pipeline settings
    season_start_date: date = field(default_factory=lambda: date(2025, 10, 20))
    download_timeout: int = 300
    headless_browser: bool = True
    mpg_source: MpgSource = MpgSource.FANTASYPROS

    def __post_init__(self) -> None:
        """Ensure data directory exists."""
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def get_http_headers(self) -> dict[str, str]:
        """Return standard HTTP headers for web requests."""
        return {
            "User-Agent": DEFAULT_USER_AGENT,
            "Referer": "https://9cat.co.il/",
            "Origin": "https://9cat.co.il",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def resolve_path(self, path: Path | str) -> Path:
        """Resolve a path relative to data directory if not absolute."""
        path = Path(path)
        if path.is_absolute():
            return path
        return self.data_dir / path


# Global settings instance
settings = AppSettings()
