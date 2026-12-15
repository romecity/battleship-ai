"""
Battleship AI — CS664 Final Project
A probabilistic reasoning agent that plays Battleship.

Core package exposing the board, ships, game, and AI strategies.
"""

from .ships import SHIPS, Ship
from .board import Board, Cell
from .game import Game

__all__ = ["SHIPS", "Ship", "Board", "Cell", "Game"]
