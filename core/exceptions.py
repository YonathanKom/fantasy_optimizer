"""Custom exceptions for the fantasy basketball application."""


class FantasyBasketballError(Exception):
    """Base exception for all application errors."""
    pass


class DataFetchError(FantasyBasketballError):
    """Raised when data fetching fails."""
    pass


class PlayerNotFoundError(FantasyBasketballError):
    """Raised when a player cannot be found in the dataset."""
    pass


class ConfigurationError(FantasyBasketballError):
    """Raised when configuration is invalid or missing."""
    pass


class ValidationError(FantasyBasketballError):
    """Raised when data validation fails."""
    pass


class OptimizationError(FantasyBasketballError):
    """Raised when optimization process fails."""
    pass