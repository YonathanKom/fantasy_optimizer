"""File I/O utilities."""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from core.exceptions import ValidationError
from utils.logging_config import get_logger

logger = get_logger(__name__)


def load_json(filepath: Path | str, default: Any = None) -> Any:
    """
    Load JSON file with error handling.
    
    Args:
        filepath: Path to JSON file
        default: Default value if file doesn't exist or is invalid
        
    Returns:
        Parsed JSON data or default value
    """
    filepath = Path(filepath)
    
    if not filepath.exists():
        logger.warning(f"JSON file not found: {filepath}")
        return default if default is not None else {}
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in {filepath}: {e}")
        return default if default is not None else {}


def save_json(
    data: Any,
    filepath: Path | str,
    indent: int = 4,
    ensure_ascii: bool = False
) -> None:
    """
    Save data to JSON file.
    
    Args:
        data: Data to serialize
        filepath: Output file path
        indent: JSON indentation
        ensure_ascii: Whether to escape non-ASCII characters
    """
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=indent, ensure_ascii=ensure_ascii)
        logger.debug(f"Saved JSON to {filepath}")
    except Exception as e:
        logger.error(f"Failed to save JSON to {filepath}: {e}")
        raise


def load_yaml(filepath: Path | str) -> dict[str, Any]:
    """
    Load YAML configuration file.
    
    Args:
        filepath: Path to YAML file
        
    Returns:
        Parsed YAML data
        
    Raises:
        ValidationError: If file is invalid or missing
    """
    filepath = Path(filepath)
    
    if not filepath.exists():
        raise ValidationError(f"YAML file not found: {filepath}")
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
            return data if data is not None else {}
    except yaml.YAMLError as e:
        raise ValidationError(f"Invalid YAML in {filepath}: {e}")


def save_yaml(data: dict[str, Any], filepath: Path | str) -> None:
    """
    Save data to YAML file.
    
    Args:
        data: Data to serialize
        filepath: Output file path
    """
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            yaml.dump(data, f, default_flow_style=False, allow_unicode=True)
        logger.debug(f"Saved YAML to {filepath}")
    except Exception as e:
        logger.error(f"Failed to save YAML to {filepath}: {e}")
        raise


def load_csv(filepath: Path | str, **kwargs) -> pd.DataFrame:
    """
    Load CSV file with error handling.
    
    Args:
        filepath: Path to CSV file
        **kwargs: Additional arguments for pd.read_csv
        
    Returns:
        DataFrame
        
    Raises:
        ValidationError: If file cannot be loaded
    """
    filepath = Path(filepath)
    
    if not filepath.exists():
        raise ValidationError(f"CSV file not found: {filepath}")
    
    try:
        return pd.read_csv(filepath, **kwargs)
    except Exception as e:
        raise ValidationError(f"Failed to load CSV from {filepath}: {e}")


def save_csv(
    df: pd.DataFrame,
    filepath: Path | str,
    index: bool = False,
    encoding: str = 'utf-8-sig',
    **kwargs
) -> None:
    """
    Save DataFrame to CSV file.
    
    Args:
        df: DataFrame to save
        filepath: Output file path
        index: Whether to include index
        encoding: File encoding
        **kwargs: Additional arguments for pd.to_csv
    """
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        df.to_csv(filepath, index=index, encoding=encoding, **kwargs)
        logger.info(f"Saved CSV to {filepath} ({len(df)} rows)")
    except Exception as e:
        logger.error(f"Failed to save CSV to {filepath}: {e}")
        raise