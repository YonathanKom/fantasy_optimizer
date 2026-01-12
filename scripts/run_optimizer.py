#!/usr/bin/env python3
"""
Entry point for roster optimization.

Usage:
    python scripts/run_optimizer.py --league DISCORD
"""

import argparse
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import pandas as pd

from config.league_presets import LeagueType, get_league_config
from config.settings import settings
from models.player import Player, PlayerStats
from models.roster import Roster
from optimization.optimizer_parallel import FantasyOptimizer
from services.projection_calculator import ProjectionCalculator
from reports.matchup_reporter import MatchupReporter
from services.statistical_analyzer import StatisticalAnalyzer
from utils.file_io import load_csv, load_yaml, load_json
from utils.logging_config import setup_logging, get_logger

logger = get_logger(__name__)


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Run fantasy basketball roster optimization"
    )
    
    parser.add_argument(
        '--league',
        type=str,
        required=True,
        choices=[lt.value for lt in LeagueType],
        help='League type to optimize for'
    )
    
    parser.add_argument(
        '--log-level',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        default='INFO',
        help='Logging level'
    )
    
    parser.add_argument(
        '--log-file',
        type=Path,
        help='Optional log file path'
    )
    
    parser.add_argument(
        '--no-report',
        action='store_true',
        help='Skip generating matchup report'
    )
    
    return parser.parse_args()


def load_projections(filepath: Path) -> pd.DataFrame:
    """Load projections from CSV."""
    logger.info(f"Loading projections from {filepath}")
    df = load_csv(filepath)
    
    # Add normalized name column if not present
    if 'Player_Lower' not in df.columns:
        df['Player_Lower'] = df['Player'].str.lower().str.strip()

    # Ensure FGM/FTM exist
    if 'FGM' not in df.columns and 'FG%' in df.columns:
        df['FGM'] = df['FGA'] * df['FG%']
    if 'FTM' not in df.columns and 'FT%' in df.columns:
        df['FTM'] = df['FTA'] * df['FT%']
    
    logger.info(f"Loaded projections for {len(df)} players")
    return df


def create_player_stats(row: pd.Series) -> PlayerStats:
    """Extract stats and Z-scores from a row into PlayerStats."""
    stats = PlayerStats(
        three_pm=float(row.get('3PM', 0)),
        pts=float(row.get('PTS', 0)),
        reb=float(row.get('REB', 0)),
        ast=float(row.get('AST', 0)),
        stl=float(row.get('STL', 0)),
        blk=float(row.get('BLK', 0)),
        tov=float(row.get('TOV', 0)),
        fgm=float(row.get('FGM', 0)),
        fga=float(row.get('FGA', 0)),
        ftm=float(row.get('FTM', 0)),
        fta=float(row.get('FTA', 0)),
        fg_pct=float(row.get('FG%', 0)),
        ft_pct=float(row.get('FT%', 0)),
        fg_impact=float(row.get('FG_Impact', 0)),
        ft_impact=float(row.get('FT_Impact', 0))
    )
    
    # Map Z-scores dynamically
    z_cols = [col for col in row.index if col.startswith('z')]
    for z_col in z_cols:
        cat = z_col[1:]
        stats.z_scores[cat] = float(row.get(z_col, 0))
        
    return stats


def build_player_lookup(
    avg_df: pd.DataFrame,
    playoff_df: pd.DataFrame, 
    season_df: pd.DataFrame,
    league_mode: str
) -> dict[str, Player]:
    """Convert DataFrames to Player object lookup."""
    logger.info("Building player lookup dictionary...")
    player_lookup = {}

    playoff_map = playoff_df.set_index('Player_Lower')
    season_map = season_df.set_index('Player_Lower')
    
    for _, row in avg_df.iterrows():
        name_lower = str(row['Player_Lower'])

        avg_stats = create_player_stats(row)
        
        # Playoff Stats
        if name_lower in playoff_map.index:
            playoff_stats = create_player_stats(playoff_map.loc[name_lower]) # type: ignore
        else:
            playoff_stats = PlayerStats()

        # Season Stats
        if name_lower in season_map.index:
            season_stats = create_player_stats(season_map.loc[name_lower]) # type: ignore
        else:
            season_stats = PlayerStats()

        positions = str(row.get('Yahoo_Pos', '')) if league_mode == 'YAHOO' else str(row.get('9Cat_Pos', ''))
        positions = {p.strip() for p in positions.split(',') if p.strip()}
        
        # Create Player
        player = Player(
            name=str(row['Player']),
            normalized_name=name_lower,
            team=str(row.get('Team', '')),
            injury_status=str(row.get('Status', '')),
            positions=positions,
            yahoo_rank=int(row['Yahoo_Rank']) if pd.notna(row.get('Yahoo_Rank')) else None,
            ninecat_rank=int(row['9Cat_Rank']) if pd.notna(row.get('9Cat_Rank')) else None,
            value_rank=int(row['Rank']) if pd.notna(row.get('Rank')) else None,
            games_played=float(season_map.at[name_lower, 'GP']), # type: ignore
            minutes_per_game=float(row.get('MPG', 0)),
            games_until_end=float(season_map.at[name_lower, 'Games_Until_End']), # type: ignore
            average_stats=avg_stats,
            playoff_stats=playoff_stats,
            season_stats=season_stats
        )
                
        player_lookup[player.normalized_name] = player
    
    logger.info(f"Built lookup for {len(player_lookup)} players")
    return player_lookup


def resolve_player_name(name: str, player_lookup: dict[str, Player], aliases: dict[str, str]) -> str | None:
    """
    Resolve a player name using lookup and aliases.
    
    Returns:
        Normalized name if found, None otherwise
    """
    normalized = name.lower().strip()
    
    # Try direct lookup
    if normalized in player_lookup:
        return normalized
    
    # Try aliases
    if normalized in aliases:
        alias_target = aliases[normalized]
        if alias_target in player_lookup:
            return alias_target
    
    return None


def build_roster_from_names(
    owner: str,
    player_names: list[str],
    player_lookup: dict[str, Player],
    aliases: dict[str, str],
    ignore_missing: list[str],
    il_slots: int,
    missing_players: list[str]
) -> Roster:
    """
    Build a Roster object from player names.
    
    Args:
        owner: Owner name
        player_names: List of player names
        player_lookup: Player lookup dictionary
        aliases: Alias mapping
        il_slots: Number of IL slots
        missing_players: List to append missing player names
        
    Returns:
        Roster object
    """
    players = []
    
    for name in player_names:
        resolved = resolve_player_name(name, player_lookup, aliases)
        if resolved:
            players.append(player_lookup[resolved])
        elif name not in ignore_missing:
            missing_players.append(name)
        else:
            players.append(Player(name=name, normalized_name=name))
    
    # Separate healthy and injured
    healthy = [p for p in players if not p.is_injured]
    injured = [p for p in players if p.is_injured]
    
    # Sort injured by value and assign to IL
    injured.sort(key=lambda p: p.playoff_value, reverse=True)
    il_players = injured[:il_slots]
    overflow_injured = injured[il_slots:]
    
    # Active roster includes healthy + overflow injured
    active_players = healthy + overflow_injured
    
    return Roster(
        owner=owner,
        active_players=active_players,
        il_players=il_players
    )


def build_free_agent_pool(
    df: pd.DataFrame,
    taken_players: set[str],
    player_lookup: dict[str, Player]
) -> list[Player]:
    """Build pool of available free agents."""
    logger.info("Building free agent pool...")
    
    available_mask = (
        (~df['Player_Lower'].isin(taken_players)) &
        (df['GP'] >= df['Games_Until_End'] * 65 / 82) &
        (df['Status'] != 'INJ')
    )
    
    available_df = df[available_mask].sort_values(
        'Player_Value', ascending=False
    )
    
    free_agents = [
        player_lookup[row['Player_Lower']]
        for _, row in available_df.iterrows()
        if row['Player_Lower'] in player_lookup
    ]
    
    logger.info(f"Found {len(free_agents)} available free agents")
    # return sorted(free_agents, key=lambda x: x.value_rank if x.value_rank else float('inf'))[:50]
    return free_agents


def parse_offered_trades(trade_list: list[str]) -> set[tuple[str, str]]:
    """Parse offered trades from YAML format."""
    offered = set()
    
    for trade_str in trade_list or []:
        if '>' in trade_str:
            parts = trade_str.split('>')
            if len(parts) == 2:
                give = parts[0].strip().lower()
                receive = parts[1].strip().lower()
                offered.add((give, receive))
    
    return offered


def display_results(moves: list[dict], my_roster: Roster) -> None:
    """Display optimization results."""
    if not moves:
        print("\n" + "=" * 80)
        print("No beneficial moves found that improve win probability")
        print("while maintaining position balance.")
        print("=" * 80)
        return
    
    # Create DataFrame for display
    df = pd.DataFrame(moves)
    
    # Format columns
    if 'Playoff_WinProb' in df.columns:
        df['Playoff_WinProb'] = df['Playoff_WinProb'].map('{:.2%}'.format)
    if 'Playoff_Diff' in df.columns:
        df['Playoff_Diff'] = df['Playoff_Diff'].map('{:+.2%}'.format)
    if 'Season_WinProb' in df.columns:
        df['Season_WinProb'] = df['Season_WinProb'].map('{:.2%}'.format)
    if 'Season_Diff' in df.columns:
        df['Season_Diff'] = df['Season_Diff'].map('{:+.2%}'.format)
    
    # Select display columns
    display_cols = ['Type', 'Action', 'Player', 'Playoff_Diff', 'Season_Diff']
    if 'Deficiency' in df.columns:
        display_cols.append('Deficiency')
    
    display_df = df[display_cols]
    
    print("\n" + "=" * 80)
    
    # Check for position warnings
    if 'Position_Balanced' in df.columns and not df['Position_Balanced'].all():
        print("⚠️  WARNING: Some moves may worsen position balance")
        print("=" * 80)
    else:
        print("RECOMMENDED MOVES (Top 20)")
        print("Sorted by: Playoff_Diff (primary), Season_Diff (secondary)")
        print("=" * 80)
    
    print(display_df.tail(20).to_string(index=False))
    print("=" * 80)
    
    # Display IL status
    if my_roster.il_players:
        il_names = [p.name for p in my_roster.il_players]
        print(f"\nIL Players: {', '.join(il_names)}")
    
    # Check for forced active injured
    from optimization.roster_manager import RosterManager
    manager = RosterManager()
    forced_injured = manager.identify_forced_active_injured(my_roster.active_players)
    
    if forced_injured:
        injured_names = [p.name for p in forced_injured]
        print(f"\n⚠️  IL Overflow: {', '.join(injured_names)}")


def main() -> int:
    """Main entry point."""
    # Parse arguments
    args = parse_args()
    
    # Setup logging
    import logging
    log_level = getattr(logging, args.log_level)
    setup_logging(level=log_level, log_file=args.log_file)
    
    try:
        # Load league configuration
        league_config = get_league_config(args.league)
        logger.info(f"Loaded configuration for {league_config.name.value} league")
        
        # Load team data
        teams_file = Path(league_config.full_path)
        if not teams_file.exists():
            logger.error(f"Teams file not found: {teams_file}")
            print(f"\n✗ Error: {teams_file} not found")
            print(f"  Create this file with your roster and opponent rosters")
            print(f"  See teams_example.yaml for format")
            return 1
        
        teams_data = load_yaml(teams_file)
        
        # Load projections
        if not settings.output_file.exists():
            logger.error(f"Projections file not found: {settings.output_file}")
            print(f"\n✗ Error: {settings.output_file} not found")
            print(f"  Run 'python scripts/run_pipeline.py' first")
            return 1
        
        # Load aliases
        aliases = load_json(settings.alias_file, default={})
        logger.info(f"Loaded {len(aliases)} player aliases")
        
        # Load all three projection types
        avg_df = load_projections(settings.output_file)
        
        # Generate playoff and season projections
        calculator = ProjectionCalculator(settings)
        schedule_df = pd.read_csv(settings.schedule_file)

        team_schedule = (
            schedule_df
            .pivot(index="Team", columns="Week", values="Games_Count")
            .fillna(0)
            .astype(int)
            .to_dict(orient="index")
        )

        playoff_df = avg_df.copy()
        calculator.apply_playoff_adjustments(playoff_df, team_schedule, league_config.playoff_weeks) # type: ignore

        season_df = avg_df.copy()
        calculator.apply_season_adjustments(season_df, team_schedule, league_config.playoff_weeks) # type: ignore
        
        # Calculate league context and Z-scores
        logger.info("Calculating league context...")
        num_teams = len(teams_data.get('opponents', {})) + 1
        analyzer = StatisticalAnalyzer(league_config.active_roster_size)
        
        logger.info("Calculating Z-scores for average projections...")
        avg_df = analyzer.calculate_z_scores(avg_df, num_teams)
        
        logger.info("Calculating Z-scores for playoff projections...")
        playoff_df = analyzer.calculate_z_scores(playoff_df, num_teams, is_playoff_mode=True)
        
        logger.info("Calculating Z-scores for season projections...")
        season_df = analyzer.calculate_z_scores(season_df, num_teams, is_playoff_mode=True)
        
        # Rebuild player lookup with updated Z-scores
        player_lookup = build_player_lookup(avg_df, playoff_df, season_df, league_config.league_mode)
        
        # Build rosters - track missing players
        logger.info("Building rosters...")
        missing_players: list[str] = []
        ignore_missing: list[str] = teams_data.get('reviewed_missing', [])
        
        my_roster = build_roster_from_names(
            owner="My Team",
            player_names=teams_data.get('my_team', []),
            player_lookup=player_lookup,
            aliases=aliases,
            ignore_missing=ignore_missing,
            il_slots=league_config.il_slots,
            missing_players=missing_players
        )
        
        opponents = {}
        for owner, player_names in teams_data.get('opponents', {}).items():
            opponents[owner] = build_roster_from_names(
                owner=owner,
                player_names=player_names,
                player_lookup=player_lookup,
                aliases=aliases,
                ignore_missing=ignore_missing,
                il_slots=league_config.il_slots,
                missing_players=missing_players
            )

        # Check if we have missing players before continuing
        if missing_players:
            print("\n" + "=" * 80)
            print("⚠ ERROR: Missing Players Not Found")
            print("=" * 80)
            print("\nThe following players could not be found in the projections data:")
            print("Please check player names or add aliases to player_aliases.json\n")
            for player_name in missing_players:
                print(f" - {player_name}")
            print("\n" + "=" * 80)
            return 1
        
        logger.info(f"Loaded {len(opponents)} opponent rosters")
        
        # Build taken players set
        taken_players = set()
        for name in teams_data.get('my_team', []):
            resolved = resolve_player_name(name, player_lookup, aliases)
            if resolved:
                taken_players.add(resolved)
        
        for roster_names in teams_data.get('opponents', {}).values():
            for name in roster_names:
                resolved = resolve_player_name(name, player_lookup, aliases)
                if resolved:
                    taken_players.add(resolved)
        
        # Build free agent pool
        free_agents = build_free_agent_pool(season_df, taken_players, player_lookup)
        
        # Calculate scaling factors
        playoff_scaling = analyzer.simulate_league_context(playoff_df, num_teams)
        season_scaling = analyzer.simulate_league_context(season_df, num_teams)
        
        # Parse additional settings
        ignored_teams = set(teams_data.get('ignore_teams', []) or [])
        ignore_matchup_teams = set(teams_data.get('ignore_matchup_teams', []) or [])
        offered_trades = parse_offered_trades(teams_data.get('offered_trades', []))
        
        print("\n" + "=" * 80)
        print(f"FANTASY OPTIMIZER - {league_config.name.value} LEAGUE")
        print("=" * 80)
        print(f"My Roster: {my_roster.active_count} active, {my_roster.il_count} IL")
        print(f"Opponents: {len(opponents)} teams")
        print(f"Free Agents: {len(free_agents)} available")
        print("=" * 80)
        
        # Generate matchup report (optional)
        if not args.no_report:
            logger.info("Generating matchup report...")
            reporter = MatchupReporter(league_config.active_roster_size)
            reporter.generate_report(
                my_roster=my_roster,
                opponents=opponents,
                scaling=playoff_scaling,  # Use playoff scaling for report
                output_file=settings.matchup_report_file
            )
            print(f"\n✓ Matchup report: {settings.matchup_report_file}")
        
        # Run optimization
        logger.info("Running optimization...")
        optimizer = FantasyOptimizer(league_config)
        
        moves = optimizer.optimize(
            my_roster=my_roster,
            opponents=opponents,
            free_agents=free_agents,
            playoff_scaling=playoff_scaling,
            season_scaling=season_scaling,
            ignored_teams=ignored_teams,
            ignore_matchup_teams=ignore_matchup_teams,
            offered_trades=offered_trades
        )
        
        # Display results
        display_results(moves, my_roster)
        
        print(f"\n✓ Optimization complete!")
        return 0
        
    except KeyboardInterrupt:
        print("\n\nOptimization interrupted by user")
        return 130
    
    except Exception as e:
        logger.error(f"Optimization failed: {e}", exc_info=True)
        print(f"\n✗ Optimization failed: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())