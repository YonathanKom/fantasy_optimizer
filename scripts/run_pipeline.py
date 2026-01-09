#!/usr/bin/env python3
"""
Entry point for DARKO data collection pipeline.

Usage:
    python scripts/run_pipeline.py [--teams NUM] [--no-z-scores]
"""

import argparse
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from dotenv import load_dotenv

from config.settings import settings
from pipelines.darko_pipeline import DARKOPipeline
from utils.logging_config import setup_logging


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Run DARKO fantasy basketball data pipeline"
    )
    
    parser.add_argument(
        '--teams',
        type=int,
        default=10,
        help='Number of teams in league (for Z-score calculation)'
    )
    
    parser.add_argument(
        '--no-z-scores',
        action='store_true',
        help='Skip Z-score calculation'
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
    
    return parser.parse_args()


def main() -> int:
    """Main entry point."""
    # Parse arguments
    args = parse_args()
    
    # Load environment variables
    load_dotenv()
    
    # Setup logging
    import logging
    log_level = getattr(logging, args.log_level)
    setup_logging(level=log_level, log_file=args.log_file)
    
    try:
        # Run pipeline
        pipeline = DARKOPipeline(settings)
        projections = pipeline.run(
            calculate_z_scores=not args.no_z_scores,
            num_teams=args.teams
        )
        
        print(f"\n✓ Success! Processed {len(projections)} players")
        print(f"  Output: {settings.output_file}")
        
        return 0
        
    except KeyboardInterrupt:
        print("\n\nPipeline interrupted by user")
        return 130
    
    except Exception as e:
        print(f"\n✗ Pipeline failed: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())