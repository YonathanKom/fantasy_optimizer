# DARKO API Refactor Design

**Date:** 2026-03-21
**Status:** Approved

## Goal

Replace the Selenium-based DARKO CSV downloader with a direct HTTP fetch from `https://www.darko.app/__data.json`. Introduce switchable MPG sources, split `projection_calculator.py` into focused modules, and establish codebase-wide best-practice standards enforced via CLAUDE.md.

---

## Section 1: New DARKO API Fetcher

### What changes

`services/data_fetchers/darko.py` (Selenium `DARKODownloader`) is deleted.

A new `services/data_fetchers/darko_api.py` is created — a `DataFrameFetcher` subclass that:
1. GETs `https://www.darko.app/__data.json`
2. Parses SvelteKit columnar format (schema array + per-player value arrays) into row-oriented records
3. Maps JSON field names to internal column names
4. Returns one unified DataFrame (replacing both `daily_df` and `talent_df`)

### Field mapping

| JSON field | Internal column | Notes |
|---|---|---|
| `player_name` | `Player` | |
| `team` | `team` | |
| `x_minutes` | `MPG` | used when `MpgSource.DARKO` |
| `pace` | `Pace` | |
| `x_fga_100` | `FGA/100` | |
| `x_fg3a_100` | `FG3A/100` | |
| `x_fg_pct` | used for FG2% derivation | no direct column |
| `x_fg3_pct` | `FG3%` | |
| `x_fta_100` | `FTA/100` | |
| `x_ft_pct` | `FT%` | |
| `x_orb_100` + `x_drb_100` | `REB/100` | summed |
| `x_ast_100` | `AST/100` | |
| `x_stl_100` | `STL/100` | |
| `x_blk_100` | `BLK/100` | |
| `x_tov_100` | `TOV/100` | |

### FG2% derivation

The JSON has no separate `FG2%` field. It is derived:

```
FG2% = (FGA * FG% - FG3A * FG3%) / (FGA - FG3A)
```

Zero-division is handled: if `FGA == FG3A`, `FG2% = 0`.

### Dependencies removed

- `selenium`, `webdriver-manager` are no longer required for DARKO data
- `services/data_fetchers/darko.py` deleted

---

## Section 2: MPG Source Switching

### MpgSource enum

Added to `core/constants.py`:

```python
class MpgSource(str, Enum):
    FANTASYPROS = "fantasypros"
    DARKO = "darko"
```

### AppSettings

New field:

```python
mpg_source: MpgSource = MpgSource.FANTASYPROS
```

Default preserves current behaviour. Can be overridden via env var or constructor argument.

### DARKOPipeline dispatch

`_fetch_mpg()` becomes a dispatcher:

```python
def _fetch_mpg(self, darko_df: pd.DataFrame) -> pd.DataFrame:
    if self.settings.mpg_source == MpgSource.DARKO:
        return _extract_darko_mpg(darko_df)
    return self._fetch_fantasypros_mpg()
```

`_extract_darko_mpg` is a pure module-level function selecting `Player_Clean` + `MPG` from the already-fetched DARKO DataFrame — no extra HTTP call.

When `MpgSource.DARKO` is active, `FantasyProsMPGFetcher` is never instantiated.

---

## Section 3: ProjectionCalculator Split

### Current problem

`services/projection_calculator.py` is 343 lines with 6-argument methods.

### New structure

| File | Responsibility | Approx lines |
|---|---|---|
| `services/per_game.py` | Possession formula, FG2% derivation, all per-game stat calculations | ~60 |
| `services/totals.py` | `convert_to_totals`, `apply_playoff_adjustments`, `apply_season_adjustments` | ~80 |
| `services/merger.py` | Join Yahoo + MPG + DARKO + 9CAT + injuries into one DataFrame | ~60 |

### PipelineData dataclass

Replaces the 6-argument `merge_data_sources` signature:

```python
@dataclass(frozen=True)
class PipelineData:
    yahoo: pd.DataFrame
    mpg: pd.DataFrame
    darko: pd.DataFrame      # unified (replaces daily + talent)
    ninecat: pd.DataFrame
    injuries: pd.DataFrame
```

`merger.merge_sources(data: PipelineData) -> pd.DataFrame`

### Transition

`services/projection_calculator.py` is kept as a thin re-export shim until all consumers are updated, then deleted.

---

## Section 4: Testing Strategy

### No mocks — real fixture data

All tests use captured real HTTP responses stored in `tests/fixtures/`:

| Fixture file | Source |
|---|---|
| `darko_data.json` | `darko.app/__data.json` (trimmed to ~10 players) |
| `fantasypros.html` | FantasyPros page snapshot |
| `ninecat_players.json` | 9CAT players API response |
| `ninecat_injuries.json` | 9CAT injuries API response |
| `nba_schedule.json` | NBA CDN schedule response |

### FakeSession

A real class (not a Mock) that serves fixture files by URL:

```python
class FakeSession:
    def get(self, url: str, **kwargs) -> FakeResponse:
        return FakeResponse(fixture_for(url))

class FakeResponse:
    def __init__(self, data: bytes): ...
    def json(self) -> dict: ...
    def raise_for_status(self) -> None: ...
```

Injected into fetchers via the existing `BaseFetcher.session` attribute.

### Test files

| File | What it tests |
|---|---|
| `tests/test_darko_api_fetcher.py` | JSON parse → correct columns, FG2% derivation, missing fields |
| `tests/test_per_game.py` | Possession formula correctness, zero FGA/FTA edge cases |
| `tests/test_merger.py` | Join behaviour, missing source DataFrames handled |
| `tests/test_mpg_source.py` | DARKO vs FantasyPros dispatch |

Each test: short setup → call → assert. No shared mutable state.

---

## Section 5: CLAUDE.md Guidelines

The project `CLAUDE.md` enforces:

- **Linting**: `ruff check .` must pass before committing
- **Type-checking**: `mypy .` must pass; `disallow_untyped_defs = true` on all new files
- **Formatting**: `black .` + isort (via ruff `I` rules) before committing
- **File size**: max ~150 lines per file
- **Function size**: max ~20 lines per function; extract named helpers
- **Arguments**: max 3–4 parameters; group extras into a dataclass
- **Tests**: no `MagicMock`/`patch`; fixture files + `FakeSession` only; real data shapes
- **Abstraction**: prefer pure functions over stateful classes; classes only when lifecycle is needed

---

## Files Changed

### New
- `services/data_fetchers/darko_api.py`
- `services/per_game.py`
- `services/totals.py`
- `services/merger.py`
- `core/pipeline_data.py` (PipelineData dataclass)
- `tests/fixtures/` (fixture files)
- `tests/conftest.py` (FakeSession, shared fixtures)
- `tests/test_darko_api_fetcher.py`
- `tests/test_per_game.py`
- `tests/test_merger.py`
- `tests/test_mpg_source.py`
- `CLAUDE.md`

### Modified
- `services/data_fetchers/darko.py` → deleted, replaced by `darko_api.py`
- `core/constants.py` — add `MpgSource` enum
- `config/settings.py` — add `mpg_source` field
- `pipelines/darko_pipeline.py` — use `DARKOApiFetcher`, `PipelineData`, MPG dispatch
- `services/projection_calculator.py` → shim, then deleted

### Unchanged
- `services/data_fetchers/fantasy_pros.py`
- `services/data_fetchers/nine_cat.py`
- `services/data_fetchers/nine_cat_injuries.py`
- `services/data_fetchers/nba_schedule.py`
- `services/data_fetchers/yahoo.py`
- `services/name_resolver.py`
- `services/statistical_analyzer.py`
