"""AI strategies for Battleship."""

from .base import BattleshipAI
from .random_ai import RandomAI
from .hunt_target import HuntTargetAI
from .probability import ProbabilityAI

# Difficulty -> AI class. Used by the API to pick an opponent in one place.
AI_BY_DIFFICULTY = {
    "easy": RandomAI,
    "medium": HuntTargetAI,
    "hard": ProbabilityAI,
}


def make_ai(difficulty="hard", size=10):
    """Return a new AI instance for the given difficulty (default hard)."""
    cls = AI_BY_DIFFICULTY.get(str(difficulty).lower(), ProbabilityAI)
    return cls(size=size)


__all__ = [
    "BattleshipAI",
    "RandomAI",
    "HuntTargetAI",
    "ProbabilityAI",
    "AI_BY_DIFFICULTY",
    "make_ai",
]
