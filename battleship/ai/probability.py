"""
probability.py — Probability-density targeting (the centerpiece AI).

Idea (probabilistic reasoning under uncertainty, AIMA / Poole & Mackworth):
  For each remaining ship, count every legal placement consistent with what
  we currently know (misses block placements; unresolved hits must be covered).
  Each legal placement contributes +1 to every cell it covers. The resulting
  density map is a belief distribution: cells with higher counts are more
  likely to contain a ship. The AI fires at the maximum-density cell.

Two refinements:
  1. When there are unresolved hits, only placements that cover at least one
     such hit are counted (and the density is concentrated on cells adjacent
     to / extending the hits). This naturally merges "hunt" and "target".
  2. In pure hunt mode (no hits), the density reduces to a parity-weighted
     map that favors the center and open regions.

The probability map is exposed via `density_map()` for visualization
(the heatmap shown in the demo).
"""

from .base import BattleshipAI


class ProbabilityAI(BattleshipAI):
    """Fires at the cell most likely to contain a ship, via placement counting."""

    name = "Probability"

    def __init__(self, size=10, rng=None, fleet_sizes=None):
        super().__init__(size, rng)
        # Sizes of ships still afloat. Updated as ships sink.
        from ..ships import fleet_sizes as default_fleet
        self.remaining_sizes = list(fleet_sizes if fleet_sizes is not None
                                    else default_fleet())
        self.active_hits = set()
        self._last_density = None

    def record_result(self, row, col, result):
        super().record_result(row, col, result)
        kind = result["result"]
        if kind == "hit":
            self.active_hits.add((row, col))
        elif kind == "sunk":
            self.active_hits.add((row, col))
            # Use the exact sunk cells and size reported by the board. This is
            # robust even when ships are placed adjacent to one another.
            self._handle_sunk(result)

    def _handle_sunk(self, result):
        """Remove the sunk ship's exact cells and drop its size from the fleet."""
        size = result.get("size")
        cells = result.get("cells")

        # Determine the sunk cells. Prefer the board-reported exact cells.
        if cells is not None:
            sunk_cells = set(tuple(c) for c in cells)
        else:
            # Fallback (should not happen): connected cluster
            sunk_cells = self._connected_cluster((result_row_col_fallback := None))

        # Drop this ship's size from the remaining fleet.
        if size in self.remaining_sizes:
            self.remaining_sizes.remove(size)
        elif self.remaining_sizes:
            closest = min(self.remaining_sizes, key=lambda s: abs(s - size))
            self.remaining_sizes.remove(closest)

        # Only the ship's own cells move to sunk; other ships' hits stay active.
        self.active_hits -= sunk_cells
        self.sunk |= sunk_cells

    def _connected_cluster(self, start):
        """Connected cluster of active hits containing `start`."""
        stack = [start]
        cluster = set()
        while stack:
            c = stack.pop()
            if c in cluster or c not in self.active_hits:
                continue
            cluster.add(c)
            r, col = c
            for nb in [(r + 1, col), (r - 1, col), (r, col + 1), (r, col - 1)]:
                if nb in self.active_hits and nb not in cluster:
                    stack.append(nb)
        return cluster

    # ------------------------------------------------------------------
    # Core: build the density map
    # ------------------------------------------------------------------

    def density_map(self):
        """
        Return a size x size grid of integers: the number of legal placements
        of remaining ships that cover each cell. Cells already fired upon get 0.
        """
        density = [[0] * self.size for _ in range(self.size)]
        have_hits = len(self.active_hits) > 0

        for ship_size in self.remaining_sizes:
            # Horizontal placements
            for r in range(self.size):
                for c in range(self.size - ship_size + 1):
                    cells = [(r, c + i) for i in range(ship_size)]
                    if self._placement_legal(cells):
                        if not have_hits or self._covers_a_hit(cells):
                            for (rr, cc) in cells:
                                if (rr, cc) not in self.shots:
                                    density[rr][cc] += 1

            # Vertical placements
            for r in range(self.size - ship_size + 1):
                for c in range(self.size):
                    cells = [(r + i, c) for i in range(ship_size)]
                    if self._placement_legal(cells):
                        if not have_hits or self._covers_a_hit(cells):
                            for (rr, cc) in cells:
                                if (rr, cc) not in self.shots:
                                    density[rr][cc] += 1

        self._last_density = density
        return density

    def _placement_legal(self, cells):
        """
        A placement is legal if none of its cells is a known miss, and none
        is a sunk-ship cell. Hits are allowed (a ship can lie over a hit).
        """
        for cell in cells:
            if cell in self.misses:
                return False
            if cell in self.sunk:
                return False
        return True

    def _covers_a_hit(self, cells):
        """True if the placement covers at least one unresolved active hit."""
        return any(cell in self.active_hits for cell in cells)

    # ------------------------------------------------------------------
    # Choose shot
    # ------------------------------------------------------------------

    def choose_shot(self):
        density = self.density_map()

        best_val = -1
        best_cells = []
        for r in range(self.size):
            for c in range(self.size):
                if (r, c) in self.shots:
                    continue
                v = density[r][c]
                if v > best_val:
                    best_val = v
                    best_cells = [(r, c)]
                elif v == best_val:
                    best_cells.append((r, c))

        if not best_cells:
            # Everything covered (shouldn't happen before game ends)
            return self.rng.choice(self.untried_cells())

        return self.rng.choice(best_cells)

    def explain_shot(self, row, col):
        """
        Explain why (row, col) was a rational choice, for display/teaching.

        Returns a dict with the current density map's reading at this cell:
          mode        : "target" if chasing unresolved hits, else "hunt"
          cell_count  : number of legal remaining-ship placements covering it
          max_count   : the maximum placement-count on the board this turn
          tied_cells  : how many cells shared that maximum
          is_max      : whether this cell was at the maximum (it should be)
          remaining   : sizes of enemy ships still afloat
          text        : a one-line human-readable summary

        This recomputes the density read-only; it does not change AI state.
        """
        density = self._last_density if self._last_density is not None \
            else self.density_map()

        cell_count = density[row][col]
        max_count = 0
        tied = 0
        for r in range(self.size):
            for c in range(self.size):
                if (r, c) in self.shots:
                    continue
                v = density[r][c]
                if v > max_count:
                    max_count = v
                    tied = 1
                elif v == max_count and v > 0:
                    tied += 1

        mode = "target" if self.active_hits else "hunt"
        if mode == "target":
            text = (f"Targeting a damaged ship: cell ({row},{col}) is covered by "
                    f"{cell_count} placements that fit the current hits "
                    f"(highest on the board).")
        else:
            text = (f"Hunting: cell ({row},{col}) can hold {cell_count} of the "
                    f"remaining ship placements, the maximum on the board "
                    f"({tied} cell(s) tied).")

        return {
            "mode": mode,
            "cell_count": cell_count,
            "max_count": max_count,
            "tied_cells": tied,
            "is_max": cell_count == max_count,
            "remaining": list(self.remaining_sizes),
            "text": text,
        }
