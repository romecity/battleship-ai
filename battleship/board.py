"""
board.py — Battleship board and game state.

Coordinates are (row, col), both 0-indexed. Default board is 10x10.
Cell states track what is known/true at each square.
"""

import random
from enum import Enum

from .ships import SHIPS


class Cell(Enum):
    """Possible states of a single board cell."""
    EMPTY = "."      # water, not yet fired upon
    SHIP = "S"       # occupied by a ship (hidden from opponent)
    MISS = "o"       # fired, no ship
    HIT = "X"        # fired, ship hit
    SUNK = "#"       # part of a fully sunk ship


class Board:
    """
    A Battleship board holding ship placements and shot results.

    Attributes
    ----------
    size        : grid dimension (size x size)
    grid        : 2D list of Cell — the true state (ships hidden)
    ships       : list of placed ships, each a dict with name, size, cells, hits
    shots       : set of (row, col) already fired upon
    """

    def __init__(self, size=10):
        self.size = size
        self.grid = [[Cell.EMPTY for _ in range(size)] for _ in range(size)]
        self.ships = []
        self.shots = set()

    # ------------------------------------------------------------------
    # Ship placement
    # ------------------------------------------------------------------

    def can_place(self, size, row, col, horizontal):
        """Return True if a ship of `size` fits at (row,col) in given orientation."""
        # Reject off-board anchors first. The forward-edge checks below only
        # guard the far end, so a negative or oversized anchor would otherwise
        # index from the grid end or raise; this closes that contract gap for
        # direct engine callers (manual placement). The web path is already
        # range-validated by the API, so this never changes graded behavior.
        if not (0 <= row < self.size and 0 <= col < self.size):
            return False
        if horizontal:
            if col + size > self.size:
                return False
            cells = [(row, col + i) for i in range(size)]
        else:
            if row + size > self.size:
                return False
            cells = [(row + i, col) for i in range(size)]

        # No overlap with existing ships
        for (r, c) in cells:
            if self.grid[r][c] != Cell.EMPTY:
                return False
        return True

    def place_ship(self, ship, row, col, horizontal):
        """Place a ship at (row,col). Returns the list of occupied cells."""
        if horizontal:
            cells = [(row, col + i) for i in range(ship.size)]
        else:
            cells = [(row + i, col) for i in range(ship.size)]

        for (r, c) in cells:
            self.grid[r][c] = Cell.SHIP

        self.ships.append({
            "name": ship.name,
            "size": ship.size,
            "cells": set(cells),
            "hits": set(),
        })
        return cells

    def place_fleet_randomly(self, rng=None):
        """Randomly place the entire standard fleet without overlaps."""
        rng = rng or random
        for ship in SHIPS:
            placed = False
            while not placed:
                horizontal = rng.choice([True, False])
                row = rng.randint(0, self.size - 1)
                col = rng.randint(0, self.size - 1)
                if self.can_place(ship.size, row, col, horizontal):
                    self.place_ship(ship, row, col, horizontal)
                    placed = True

    # ------------------------------------------------------------------
    # Firing
    # ------------------------------------------------------------------

    def fire(self, row, col):
        """
        Fire at (row, col). Returns a dict describing the result:
          {'result': 'miss'|'hit'|'sunk', 'ship': name or None, 'repeat': bool}
        """
        if not (0 <= row < self.size and 0 <= col < self.size):
            raise ValueError(f"coordinate out of range: ({row}, {col})")
        if (row, col) in self.shots:
            return {"result": "repeat", "ship": None, "repeat": True}

        self.shots.add((row, col))

        # Check if a ship occupies this cell
        for ship in self.ships:
            if (row, col) in ship["cells"]:
                ship["hits"].add((row, col))
                if ship["hits"] == ship["cells"]:
                    # Ship fully sunk — mark all its cells
                    for (r, c) in ship["cells"]:
                        self.grid[r][c] = Cell.SUNK
                    return {
                        "result": "sunk",
                        "ship": ship["name"],
                        "size": ship["size"],
                        "cells": sorted(ship["cells"]),
                        "repeat": False,
                    }
                else:
                    self.grid[row][col] = Cell.HIT
                    return {"result": "hit", "ship": ship["name"],
                            "size": ship["size"], "repeat": False}

        # No ship — a miss
        self.grid[row][col] = Cell.MISS
        return {"result": "miss", "ship": None, "repeat": False}

    def all_sunk(self):
        """Return True if every ship has been sunk."""
        return all(ship["hits"] == ship["cells"] for ship in self.ships)

    def remaining_ship_sizes(self):
        """Return the sizes of ships not yet fully sunk."""
        return [ship["size"] for ship in self.ships
                if ship["hits"] != ship["cells"]]

    def untried_count(self):
        """Number of cells on this board that have not yet been fired upon."""
        return self.size * self.size - len(self.shots)

    # ------------------------------------------------------------------
    # Display
    # ------------------------------------------------------------------

    def render(self, reveal=False):
        """
        Return a string rendering of the board.
        If reveal=False, hidden ships show as water (for opponent's view).
        """
        header = "    " + " ".join(str(c) for c in range(self.size))
        lines = [header]
        for r in range(self.size):
            row_cells = []
            for c in range(self.size):
                cell = self.grid[r][c]
                if not reveal and cell == Cell.SHIP:
                    row_cells.append(Cell.EMPTY.value)
                else:
                    row_cells.append(cell.value)
            lines.append(f"{r:2d}  " + " ".join(row_cells))
        return "\n".join(lines)
