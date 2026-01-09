"""Player name normalization and resolution service."""

import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import pandas as pd

from utils.file_io import load_json, save_json
from utils.logging_config import get_logger

logger = get_logger(__name__)


class PlayerNameResolver:
    """
    Handles player name normalization and alias management.
    
    Provides fuzzy matching for resolving name discrepancies
    across different data sources.
    """
    
    # Patterns to remove
    SUFFIX_PATTERN = re.compile(r'\s+(jr|sr|ii|iii|iv)$', re.IGNORECASE)
    
    def __init__(self, alias_file: Path, ignored_file: Path):
        """
        Initialize name resolver.
        
        Args:
            alias_file: Path to JSON file with name aliases
            ignored_file: Path to JSON file with ignored match suggestions
        """
        self.alias_file = alias_file
        self.ignored_file = ignored_file
        self.aliases = load_json(alias_file, default={})
        self.ignored_matches = load_json(ignored_file, default={})
        logger.info(f"Loaded {len(self.aliases)} name aliases")
    
    def normalize_name(self, name: str) -> str:
        """
        Normalize a player name for consistent matching.
        
        Process:
        1. Unicode normalization (remove accents)
        2. Lowercase conversion
        3. Remove periods and apostrophes
        4. Remove generational suffixes (Jr, Sr, II, III, IV)
        5. Apply stored aliases
        
        Args:
            name: Raw player name
            
        Returns:
            Normalized name string
        """
        if pd.isna(name) or not name:
            return ""
        
        # Convert to string and normalize Unicode
        name_str = str(name)
        normalized = unicodedata.normalize('NFKD', name_str)
        normalized = ''.join(
            c for c in normalized if not unicodedata.combining(c)
        )
        
        # Clean and lowercase
        normalized = normalized.lower().strip()
        normalized = normalized.replace('.', '').replace("'", "")
        
        # Remove generational suffixes
        normalized = self.SUFFIX_PATTERN.sub('', normalized).strip()
        
        # Apply alias mapping
        return self.aliases.get(normalized, normalized)
    
    def resolve_mismatches(
        self,
        df: pd.DataFrame,
        master_names: set[str],
        source_label: str,
        name_column: str = 'Player_Clean'
    ) -> None:
        """
        Interactively resolve player name mismatches.
        
        Args:
            df: DataFrame with normalized name column
            master_names: Set of canonical player names
            source_label: Description of data source
            name_column: Name of the column containing normalized names
        """
        if df.empty or name_column not in df.columns:
            return
        
        current_names = set(df[name_column].dropna().unique())
        claimed_names = current_names.intersection(master_names)
        unmatched = [n for n in current_names if n not in master_names and n]
        
        if not unmatched:
            logger.info(f"{source_label}: All {len(current_names)} names matched")
            return
        
        logger.warning(
            f"{source_label}: {len(unmatched)} unmatched names requiring resolution"
        )
        
        has_updates = False
        
        for name in unmatched:
            candidates = self._find_candidates(
                name, master_names, claimed_names, current_names
            )
            
            if not candidates:
                logger.debug(f"No candidates found for '{name}'")
                continue
            
            resolved = self._prompt_user_resolution(name, candidates)
            
            if resolved and resolved != 'SKIP':
                self.aliases[name] = resolved
                claimed_names.add(resolved)
                has_updates = True
                logger.info(f"Resolved '{name}' -> '{resolved}'")
        
        if has_updates:
            self._save_mappings()
            
            # Reapply normalization with new aliases
            if 'Player' in df.columns:
                df[name_column] = df['Player'].apply(self.normalize_name)
            elif 'Name' in df.columns:
                df[name_column] = df['Name'].apply(self.normalize_name)
    
    def _find_candidates(
        self,
        name: str,
        master_names: set[str],
        claimed_names: set[str],
        current_names: set[str]
    ) -> list[str]:
        """
        Find potential match candidates based on surname similarity.
        
        Returns candidates sorted by string similarity score.
        """
        name_parts = name.split()
        if not name_parts:
            return []
        
        surname = name_parts[-1]
        surname_parts = set(surname.split('-')) | {surname}
        
        candidates = []
        
        for master_name in master_names:
            # Skip if already claimed or explicitly ignored
            if master_name in claimed_names:
                continue
            if master_name in self.ignored_matches.get(name, []):
                continue
            
            # Check surname similarity
            master_parts = master_name.split()
            if not master_parts:
                continue
            
            master_surname = master_parts[-1]
            master_surname_parts = set(master_surname.split('-')) | {master_surname}
            
            if not surname_parts.intersection(master_surname_parts):
                continue
            
            # Avoid suggesting names that conflict with other entries
            if master_name in current_names and master_name != name:
                continue
            
            candidates.append(master_name)
        
        # Sort by similarity score
        candidates.sort(
            key=lambda x: SequenceMatcher(None, name, x).ratio(),
            reverse=True
        )
        
        return candidates
    
    def _prompt_user_resolution(
        self,
        name: str,
        candidates: list[str]
    ) -> Optional[str]:
        """
        Prompt user to resolve a name mismatch interactively.
        
        Returns:
            - Resolved name if user confirms a match
            - 'SKIP' if user wants to skip
            - None if all candidates rejected
        """
        print(f"\n  Unmatched: '{name}'")
        
        for suggestion in candidates:
            response = input(
                f"  Match to '{suggestion}'? (y/n/custom/skip): "
            ).strip().lower()
            
            if response == 'y':
                return suggestion
            
            elif response == 'n':
                # Add to ignored list
                if name not in self.ignored_matches:
                    self.ignored_matches[name] = []
                self.ignored_matches[name].append(suggestion)
            
            elif response == 'skip':
                return 'SKIP'
            
            elif len(response) > 1:
                # User provided custom name
                return self.normalize_name(response)
        
        return None
    
    def _save_mappings(self) -> None:
        """Save aliases and ignored matches to files."""
        save_json(self.aliases, self.alias_file)
        save_json(self.ignored_matches, self.ignored_file)
        logger.debug("Saved name resolution mappings")