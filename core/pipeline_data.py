"""Typed container for pipeline input DataFrames."""

from dataclasses import dataclass

import pandas as pd


@dataclass
class PipelineData:
    """Input data for merger.merge_sources.

    mpg schema:    Player_Clean (str), MPG (float)
    darko schema:  Player (str), Player_Clean (str), team (str),
                   MPG (float), Pace (float), FGA/100, FG3A/100,
                   FG2%, FG3%, FTA/100, FT%, REB/100, AST/100,
                   STL/100, BLK/100, TOV/100 (all float)
    """

    yahoo: pd.DataFrame
    mpg: pd.DataFrame
    darko: pd.DataFrame
    ninecat: pd.DataFrame
    injuries: pd.DataFrame
