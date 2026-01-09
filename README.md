# NBA Fantasy Basketball Analytics

A comprehensive data pipeline and optimization framework for fantasy basketball using DARKO projections.

## Features

- **Automated Data Collection**: Fetches data from multiple sources (DARKO, FantasyPros, 9CAT, Yahoo)
- **Player Name Resolution**: Intelligent fuzzy matching across different data sources
- **Statistical Analysis**: Z-score calculations and league context simulation
- **Roster Optimization**: Position eligibility analysis using Hall's Marriage Theorem
- **Matchup Analysis**: Detailed win probability calculations

## Project Structure

```
fantasy_basketball/
├── config/              # Configuration and league presets
├── core/                # Core constants and exceptions
├── models/              # Data models (Player, Roster, etc.)
├── services/            # Data fetchers and calculators
├── optimization/        # Roster optimization logic
├── reports/             # Report generation
├── utils/               # Utilities (logging, file I/O)
├── pipelines/           # Main pipeline orchestration
└── scripts/             # Entry point scripts
```

## Installation

### Prerequisites

- Python 3.10 or higher
- Chrome browser (for Selenium automation)

### Setup

1. Clone the repository:
```bash
git clone <repository-url>
cd fantasy_basketball
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. (Optional) Install development dependencies:
```bash
pip install -r requirements-dev.txt
```

5. Configure environment variables:
```bash
cp .env.example .env
# Edit .env with your settings
```

## Usage

### 1. Run Data Pipeline

Collect data and generate projections:

```bash
python scripts/run_pipeline.py
```

Options:
- `--teams NUM`: Number of teams in league (default: 12)
- `--no-z-scores`: Skip Z-score calculation
- `--log-level LEVEL`: Set logging level (DEBUG, INFO, WARNING, ERROR)

Example:
```bash
python scripts/run_pipeline.py --teams 10 --log-level DEBUG
```

### 2. Run Optimizer

Optimize your roster (REQUIRES IMPLEMENTATION):

```bash
python scripts/run_optimizer.py --league DISCORD
```

Available leagues: DISCORD, TELEGRAM, YAHOO

### 3. Configure Your League

Create a teams file (e.g., `data/teams/teams_discord.yaml`):

```yaml
my_team:
  - LeBron James
  - Stephen Curry
  - Kevin Durant
  # ... more players

opponents:
  TeamOwner1:
    - Giannis Antetokounmpo
    - Luka Doncic
    # ... more players
  
  TeamOwner2:
    - Nikola Jokic
    - Joel Embiid
    # ... more players

# Optional settings
ignore_teams:
  - TeamOwner3  # Don't consider trades with this team

offered_trades:
  - LeBron James > Giannis Antetokounmpo  # Already offered

reviewed_missing:
  - Unknown Player Name  # Suppress warnings for this player
```

## Data Sources

1. **DARKO Projections** (via Selenium):
   - Daily per-game projections
   - Talent skill ratings (per-100 possessions)

2. **FantasyPros**:
   - Minutes per game projections

3. **9CAT API**:
   - Player positions and rankings

4. **Yahoo Fantasy**:
   - Player rosters and statistics

5. **NBA CDN**:
   - Team schedules for playoff adjustments

## Configuration

### League Presets

Modify `config/league_presets.py` to customize league settings:

```python
DISCORD_CONFIG = LeagueConfig(
    name=LeagueType.DISCORD,
    teams_file='teams_discord.yaml',
    il_slots=2,
    position_column='9Cat_Pos',
    playoff_weeks=(19, 20, 21)
)
```

### Application Settings

Edit `config/settings.py` for application-wide settings:

```python
@dataclass(frozen=True)
class AppSettings:
    season_start_date: date = date(2025, 10, 20)
    download_timeout: int = 300
    headless_browser: bool = True
    # ... more settings
```

## Implementing Optimization Logic

The optimization module is intentionally left blank for you to implement. See `optimization/optimizer.py` for the stub class.

### Suggested Implementation Approach:

1. **Calculate Baseline Metrics**:
   ```python
   baseline_deficiency = self.position_analyzer.calculate_deficiency(roster)
   current_win_prob = self._calculate_win_probability(...)
   ```

2. **Evaluate Potential Moves**:
   - ADD: When under roster limit
   - DROP: When over roster limit
   - SWAP: Drop player + add free agent
   - TRADE: Exchange players with opponents

3. **Filter and Score Moves**:
   - Check position eligibility
   - Calculate new win probability
   - Consider roster constraints

4. **Return Recommendations**:
   ```python
   return [
       {
           'Type': 'WAIVER',
           'Action': 'Drop Player X',
           'Player': 'Add Player Y',
           'Win_Prob': 0.58,
           'Diff': +0.03
       },
       # ... more moves
   ]
   ```

## Development

### Code Style

Format code with Black:
```bash
black .
```

Sort imports with isort:
```bash
isort .
```

Lint with Ruff:
```bash
ruff check .
```

### Type Checking

Run MyPy:
```bash
mypy .
```

### Testing

Run tests with pytest:
```bash
pytest
```

With coverage:
```bash
pytest --cov
```

## Architecture Principles

1. **Single Responsibility**: Each class has one clear purpose
2. **Dependency Injection**: Dependencies passed via constructors
3. **Type Safety**: Full type hints throughout
4. **Error Handling**: Custom exceptions with proper context
5. **Logging**: Structured logging instead of print statements
6. **Testability**: Pure functions and mockable dependencies
7. **Configuration**: Centralized, immutable settings
8. **Modularity**: Clear boundaries between modules

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linters
5. Submit a pull request

## License

MIT License - see LICENSE file for details

## Acknowledgments

- [DARKO](https://apanalytics.shinyapps.io/DARKO/) for projections
- [FantasyPros](https://www.fantasypros.com/) for MPG data
- [9CAT](https://9cat.co.il/) for player rankings

## Support

For issues and questions:
- Open an issue on GitHub
- Check existing documentation
- Review code comments and docstrings

---

**Note**: The optimizer logic is intentionally left for you to implement based on your specific league rules and strategy preferences.