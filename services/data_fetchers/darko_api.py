"""HTTP fetcher for darko.app/__data.json."""

from typing import Any, cast

import pandas as pd

from core.exceptions import DataFetchError
from services.data_fetchers.base import DataFrameFetcher
from utils.logging_config import get_logger

logger = get_logger(__name__)

_FIELD_MAP: dict[str, str] = {
    "player_name": "Player",
    "team_name": "team",
    "x_minutes": "MPG",
    "x_pace": "Pace",
    "x_fga_100": "FGA/100",
    "x_fg3a_100": "FG3A/100",
    "x_fg3_pct": "FG3%",
    "x_fta_100": "FTA/100",
    "x_ft_pct": "FT%",
    "x_ast_100": "AST/100",
    "x_stl_100": "STL/100",
    "x_blk_100": "BLK/100",
    "x_tov_100": "TOV/100",
}


class DARKOApiFetcher(DataFrameFetcher):
    """Fetches player projections from darko.app/__data.json."""

    def fetch(self) -> pd.DataFrame:
        logger.info("Fetching DARKO projections from darko.app API...")
        raw = self.fetch_json(self.settings.DARKO_URL)
        players = _parse_sveltekit(raw)
        df = _build_dataframe(players)
        logger.info(f"Fetched DARKO data for {len(df)} players")
        return df


def _parse_sveltekit(json_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse SvelteKit index-deduplication format into player dicts."""
    nodes = json_data.get("nodes")
    if not nodes:
        raise DataFetchError("darko.app response missing 'nodes' array")
    data_node = _find_data_node(nodes)
    flat: list[Any] = data_node["data"]
    root = _resolve(flat, 0)
    players_list = root.get("players")
    if players_list is None:
        raise DataFetchError("darko.app response: no 'players' key in root object")
    return cast(list[dict[str, Any]], players_list)


def _find_data_node(nodes: list[Any]) -> dict[str, Any]:
    """Return the first node with a 'data' key containing a list."""
    for node in nodes:
        if isinstance(node, dict) and isinstance(node.get("data"), list):
            return node
    raise DataFetchError("No data payload found in darko.app response nodes")


def _resolve(flat: list[Any], index: int) -> Any:
    """Resolve index to value, recursively resolving nested dicts and lists."""
    val = flat[index]
    if isinstance(val, dict):
        return {k: _resolve(flat, v) for k, v in val.items()}
    if isinstance(val, list):
        return [_resolve(flat, i) for i in val]
    return val


def _build_dataframe(players: list[dict[str, Any]]) -> pd.DataFrame:
    """Map player dicts to internal column schema and derive FG2%."""
    mapped = []
    for rec in players:
        row: dict[str, Any] = {
            internal: rec[raw]
            for raw, internal in _FIELD_MAP.items()
            if raw in rec
        }
        row["REB/100"] = rec.get("x_orb_100", 0.0) + rec.get("x_drb_100", 0.0)
        row["FG2%"] = _derive_fg2_pct(
            rec.get("x_fga_100", 0.0),
            rec.get("x_fg3a_100", 0.0),
            rec.get("x_fg_pct", 0.0),
            rec.get("x_fg3_pct", 0.0),
        )
        mapped.append(row)
    return pd.DataFrame(mapped)


def _derive_fg2_pct(
    fga_100: float, fg3a_100: float, fg_pct: float, fg3_pct: float
) -> float:
    """FG2% = (FGA_100*FG% - FG3A_100*FG3%) / (FGA_100 - FG3A_100)."""
    denom = fga_100 - fg3a_100
    if denom == 0:
        return 0.0
    return (fga_100 * fg_pct - fg3a_100 * fg3_pct) / denom
