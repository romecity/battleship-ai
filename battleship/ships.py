"""
ships.py — Ship definitions for Battleship.

Standard Hasbro Battleship fleet: 5 ships of sizes 5, 4, 3, 3, 2.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Ship:
    """A ship type: a name and a length (number of cells it occupies)."""
    name: str
    size: int


# Standard Battleship fleet
SHIPS = [
    Ship("Carrier", 5),
    Ship("Battleship", 4),
    Ship("Cruiser", 3),
    Ship("Submarine", 3),
    Ship("Destroyer", 2),
]


def fleet_sizes():
    """Return the list of ship sizes in the standard fleet."""
    return [ship.size for ship in SHIPS]


def total_ship_cells():
    """Total number of cells occupied by the whole fleet (sum of sizes)."""
    return sum(ship.size for ship in SHIPS)
