"""
random_ai.py — Baseline strategy: fire at a random untried cell.

This is the control group for the benchmark. It uses no reasoning at all,
so it shows how many shots a purely random agent needs on average.
"""

from .base import BattleshipAI


class RandomAI(BattleshipAI):
    """Fires at a uniformly random cell that has not been tried yet."""

    name = "Random"

    def choose_shot(self):
        candidates = self.untried_cells()
        return self.rng.choice(candidates)
