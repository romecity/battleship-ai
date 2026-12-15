"""
base.py — Abstract base class for Battleship AI strategies.

An AI observes the results of its own shots (its "knowledge board") and
chooses the next cell to fire at. It never sees the opponent's hidden ships.
"""

from abc import ABC, abstractmethod


class BattleshipAI(ABC):
    """
    Base class for a Battleship-playing agent.

    The agent maintains its own view of the opponent's board:
      - self.shots   : set of (row, col) already fired
      - self.hits    : set of (row, col) that were hits (not yet known sunk)
      - self.misses  : set of (row, col) that were misses
      - self.sunk    : set of (row, col) belonging to sunk ships
    """

    def __init__(self, size=10, rng=None):
        import random as _random
        self.size = size
        self.rng = rng or _random.Random()
        self.shots = set()
        self.hits = set()
        self.misses = set()
        self.sunk = set()
        self.remaining_sizes = None   # updated by the game loop if provided

    @abstractmethod
    def choose_shot(self):
        """Return the (row, col) the AI wants to fire at next."""
        raise NotImplementedError

    def record_result(self, row, col, result):
        """
        Update internal knowledge given the result of firing at (row, col).

        `result` is the dict returned by Board.fire():
          {'result': 'miss'|'hit'|'sunk', 'ship': name, 'repeat': bool}
        """
        self.shots.add((row, col))
        kind = result["result"]
        if kind == "miss":
            self.misses.add((row, col))
        elif kind == "hit":
            self.hits.add((row, col))
        elif kind == "sunk":
            # The last cell was a hit that completed a ship.
            self.hits.add((row, col))
            # Move all connected hits into sunk (handled more precisely by
            # subclasses that track ship shapes; base keeps it simple).

    def all_cells(self):
        """Generate every (row, col) on the board."""
        for r in range(self.size):
            for c in range(self.size):
                yield (r, c)

    def untried_cells(self):
        """Cells not yet fired upon."""
        return [cell for cell in self.all_cells() if cell not in self.shots]
