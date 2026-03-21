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
1. GETs `https://www.darko.app/__data.json` (from `AppSettings.DARKO_URL`)
2. Parses SvelteKit columnar format into row-oriented records
3. Maps JSON field names to internal column names
4. Returns one unified DataFrame (replacing both `daily_df` and `talent_df`)

### SvelteKit `__data.json` parsing algorithm

The response is a nested JSON envelope. The parsing strategy:

1. Load the top-level JSON. Locate the `nodes` array.
2. Walk `nodes` to find the node that contains a `data` key which is itself an array (this is the payload node; typically `nodes[1]` or similar — the implementation should scan for it rather than hardcode an index).
3. Inside the payload, find a key that holds an array of field-name strings (the schema). This will be a list of strings like `["player_name", "team", "x_minutes", ...]`. Call it `columns`.
4. Find the sibling key that holds a list of per-player arrays of values. Each inner array has one value per column. Call it `rows`.
5. Zip `columns` with each row to produce a list of dicts, then build a DataFrame.

If the format changes (e.g., `nodes` is missing or `columns`/`rows` are not found), raise `DataFetchError` with a descriptive message.

### Field mapping

| JSON field | Internal column | Notes |
|---|---|---|
| `player_name` | `Player` | |
| `team` | `team` | |
| `x_minutes` | `MPG` | used when `MpgSource.DARKO` |
| `pace` | `Pace` | |
| `x_fga_100` | `FGA/100` | per-100 source column |
| `x_fg3a_100` | `FG3A/100` | per-100 source column |
| `x_fg_pct` | used for FG2% derivation only | not stored as a column |
| `x_fg3_pct` | `FG3%` | |
| `x_fta_100` | `FTA/100` | per-100 source column |
| `x_ft_pct` | `FT%` | |
| `x_orb_100` + `x_drb_100` | `REB/100` | summed |
| `x_ast_100` | `AST/100` | |
| `x_stl_100` | `STL/100` | |
| `x_blk_100` | `BLK/100` | |
| `x_tov_100` | `TOV/100` | |

### FG2% derivation

The JSON has no separate `FG2%` field. Derived from raw JSON values:

```
FG2% = (x_fga_100 * x_fg_pct - x_fg3a_100 * x_fg3_pct) / (x_fga_100 - x_fg3a_100)
```

`x_fg_pct` is the overall field-goal percentage — used only in this derivation, not stored as a column. Zero-division handled: if `x_fga_100 == x_fg3a_100`, `FG2% = 0`.

### PipelineData.darko schema

The unified `darko_df` carries the mapped column names from the field mapping table above, plus `FG2%` (derived). Downstream modules (`per_game.py`, `merger.py`) code against these mapped names, not the raw JSON names.

### DARKO URL

`AppSettings.DARKO_URL` (`ClassVar`) is updated from `https://apanalytics.shinyapps.io/DARKO/` to `https://www.darko.app/__data.json`.

### Dependencies removed

- `selenium`, `webdriver-manager` no longer required for DARKO data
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

New field (plain default; `MpgSource` is an immutable enum, no `field(default_factory=...)` needed):

```python
mpg_source: MpgSource = MpgSource.FANTASYPROS
```

Default preserves current behaviour. Can be overridden via constructor argument or env var.

### Pipeline execution order

New phase order in `DARKOPipeline.run()`:

1. DARKO API fetch → `darko_df`
2. MPG dispatch → `mpg_df` (uses `darko_df` if `MpgSource.DARKO`; fetches FantasyPros otherwise)
3. 9CAT → `ninecat_df`
4. Yahoo → `yahoo_df`
5. Injuries → `injuries_df`
6. NBA Schedule → `schedule_df`
7. Name resolution (see below)
8. Build `PipelineData`, call `merger.merge_sources`

### DARKOPipeline MPG dispatch

```python
def _fetch_mpg(self, darko_df: pd.DataFrame) -> pd.DataFrame:
    if self.settings.mpg_source == MpgSource.DARKO:
        return _extract_darko_mpg(darko_df)
    return self._fetch_fantasypros_mpg()
```

`_extract_darko_mpg` is a pure module-level function that selects `Player_Clean` + `MPG` from `darko_df` — no HTTP call. When `MpgSource.DARKO`, `FantasyProsMPGFetcher` is never instantiated.

### Name resolution

`_resolve_names` takes 4 params (excluding `self`):

```python
def _resolve_names(self, yahoo_df, darko_df, ninecat_df, espn_injuries_df)
```

It does **not** receive `mpg_df`. Instead, `resolve_mismatches` on the FantasyPros `mpg_df` (when `mpg_source == FANTASYPROS`) is called in `run()` directly, immediately after `_fetch_mpg` returns — before `PipelineData` is built. This keeps `_resolve_names` source-agnostic.

`_resolve_names` does:
- Builds `master_names` from `yahoo_df["Player_Clean"]`
- `normalize_name` on `darko_df["Player"]` → `darko_df["Player_Clean"]`
- `resolve_mismatches` on `darko_df`
- `resolve_mismatches` on `ninecat_df` (if non-empty)
- `resolve_mismatches` on `espn_injuries_df` (if non-empty)
- **Returns `master_names`**

In `run()`, when `mpg_source == FANTASYPROS`, after `_resolve_names` returns `master_names`, call `resolve_mismatches(mpg_df, master_names, "FantasyPros")` directly before building `PipelineData`.

---

## Section 3: ProjectionCalculator Split

### New file structure

| File | Responsibility | Approx lines |
|---|---|---|
| `services/per_game.py` | Possession formula, FG2% applied to per-game stats | ~60 |
| `services/totals.py` | `convert_to_totals`, `apply_playoff_adjustments`, `apply_season_adjustments` | ~120 |
| `services/merger.py` | Join Yahoo + MPG + DARKO + 9CAT + injuries into one DataFrame | ~60 |

### PipelineData dataclass

Plain dataclass (not `frozen` — `pd.DataFrame` is not hashable):

```python
@dataclass
class PipelineData:
    yahoo: pd.DataFrame
    mpg: pd.DataFrame        # schema: Player_Clean + MPG (canonical for both sources)
    darko: pd.DataFrame      # schema: mapped column names from Section 1 field table + FG2%
    ninecat: pd.DataFrame
    injuries: pd.DataFrame
```

**`mpg` schema:** `Player_Clean` + `MPG`. Both sources normalise to this before `PipelineData` is built.

**`darko` schema:** The mapped column names from the Section 1 field mapping table (`Player`, `Player_Clean`, `team`, `MPG`, `Pace`, `FGA/100`, `FG3A/100`, `FG2%`, `FG3%`, `FTA/100`, `FT%`, `REB/100`, `AST/100`, `STL/100`, `BLK/100`, `TOV/100`).

`merger.merge_sources(data: PipelineData) -> pd.DataFrame`

### Transition shim

`services/projection_calculator.py` becomes a thin re-export shim during migration:

```python
# projection_calculator.py — SHIM, delete after migration
from services.merger import merge_sources
from services.per_game import calculate_per_game
from services.totals import convert_to_totals, apply_playoff_adjustments, apply_season_adjustments

class ProjectionCalculator:
    """Shim: delegates to new modules. Delete once all callers are updated."""
    def merge_data_sources(self, ...):
        ...  # delegates to merger.merge_sources
    def calculate_per_game_projections(self, df):
        calculate_per_game(df)
    # etc.
```

The shim preserves the `ProjectionCalculator` class name and the two methods called by `darko_pipeline.py` (`merge_data_sources`, `calculate_per_game_projections`). The shim's `merge_data_sources` keeps the old 6-param signature as a **deliberate backward-compatibility exception** to the 3-4 param rule — it is legacy surface, not new code. Once `darko_pipeline.py` is updated to call the new modules directly via `PipelineData`, the shim is deleted and the exception disappears.

---

## Section 4: Testing Strategy

### No mocks — real fixture data

All tests use captured real HTTP responses in `tests/fixtures/`:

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
    def __init__(self, data: bytes) -> None: ...
    def json(self) -> dict: ...
    @property
    def text(self) -> str: ...   # returns str (decoded from bytes), matches requests.Response.text contract
    def raise_for_status(self) -> None: ...
```

Injected into fetchers via the existing `BaseFetcher.session` attribute.

### Test files

| File | What it tests |
|---|---|
| `tests/test_darko_api_fetcher.py` | JSON parse → correct columns, FG2% derivation, missing fields |
| `tests/test_per_game.py` | Possession formula, zero FGA/FTA edge cases |
| `tests/test_merger.py` | Join behaviour, missing source DataFrames |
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
- **Arguments**: max 3–4 non-`self` parameters; group extras into a dataclass
- **Tests**: no `MagicMock`/`patch`; fixture files + `FakeSession` only; real data shapes
- **Abstraction**: prefer pure functions over stateful classes; classes only when lifecycle is needed

---

## Files Changed

### New
- `services/data_fetchers/darko_api.py`
- `services/per_game.py`
- `services/totals.py`
- `services/merger.py`
- `core/pipeline_data.py` (`PipelineData` dataclass)
- `tests/fixtures/` (fixture files)
- `tests/conftest.py` (`FakeSession`, shared fixtures)
- `tests/test_darko_api_fetcher.py`
- `tests/test_per_game.py`
- `tests/test_merger.py`
- `tests/test_mpg_source.py`
- `CLAUDE.md`

### Modified
- `services/data_fetchers/darko.py` → deleted, replaced by `darko_api.py`
- `core/constants.py` — add `MpgSource` enum
- `config/settings.py` — add `mpg_source` field, update `DARKO_URL`
- `pipelines/darko_pipeline.py` — new phase order, `PipelineData`, MPG dispatch, updated `_resolve_names` call
- `services/projection_calculator.py` → shim, then deleted

### Unchanged
- `services/data_fetchers/fantasy_pros.py`
- `services/data_fetchers/nine_cat.py`
- `services/data_fetchers/nine_cat_injuries.py`
- `services/data_fetchers/nba_schedule.py`
- `services/data_fetchers/yahoo.py`
- `services/name_resolver.py`
- `services/statistical_analyzer.py`
