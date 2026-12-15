"""
hunt_target.py — Hunt/Target strategy.

Two modes:
  HUNT   : no unresolved hits — fire on a parity grid (checkerboard) to find
           ships efficiently (every ship of size >= 2 must touch a parity cell).
  TARGET : there are unresolved hits — fire at cells adjacent to known hits,
           preferring to extend along a line once two hits are collinear.

This is a classic heuristic agent: it reacts to percepts (hit/miss) and
switches behavior based on its belief state, with no probability model.
"""

from .base import BattleshipAI


class HuntTargetAI(BattleshipAI):
    """Hunt in parity mode, switch to targeting around hits."""

    name = "Hunt/Target"

    def __init__(self, size=10, rng=None):
        super().__init__(size, rng)
        # Hits that belong to ships not yet sunk (the ones we are chasing)
        self.active_hits = set()

    def record_result(self, row, col, result):
        super().record_result(row, col, result)
        kind = result["result"]
        if kind == "hit":
            self.active_hits.add((row, col))
        elif kind == "sunk":
            self.active_hits.add((row, col))
            # Ship sunk: remove its exact cells (reported by the board) from
            # the active-hit set so we stop targeting around them.
            cells = result.get("cells")
            if cells is not None:
                self.active_hits -= set(tuple(c) for c in cells)
            else:
                self._clear_sunk_cluster((row, col))

    def _clear_sunk_cluster(self, start):
        """Remove the connected cluster of active hits containing `start`."""
        stack = [start]
        cluster = set()
        while stack:
            cell = stack.pop()
            if cell in cluster:
                continue
            if cell in self.active_hits:
                cluster.add(cell)
                r, c = cell
                for nb in [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]:
                    if nb in self.active_hits and nb not in cluster:
                        stack.append(nb)
        self.active_hits -= cluster

    def _neighbors(self, cell):
        """In-bounds orthogonal neighbors of a cell."""
        r, c = cell
        for nr, nc in [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]:
            if 0 <= nr < self.size and 0 <= nc < self.size:
                yield (nr, nc)

    def choose_shot(self):
        # TARGET mode: we have unresolved hits to chase
        if self.active_hits:
            target = self._choose_target()
            if target is not None:
                return target

        # HUNT mode: parity search (checkerboard) among untried cells
        parity_cells = [
            (r, c) for (r, c) in self.untried_cells() if (r + c) % 2 == 0
        ]
        if parity_cells:
            return self.rng.choice(parity_cells)

        # Fallback: any untried cell
        return self.rng.choice(self.untried_cells())

    def _choose_target(self):
        """Pick a cell adjacent to active hits, preferring to extend a line."""
        # If two or more active hits are collinear, extend along that line.
        candidates = []

        # Try to extend lines first
        for cell in self.active_hits:
            r, c = cell
            # Horizontal line extension
            if (r, c + 1) in self.active_hits or (r, c - 1) in self.active_hits:
                for nc in (c + 1, c - 1):
                    nb = (r, nc)
                    if self._valid_target(nb):
                        candidates.append(nb)
            # Vertical line extension
            if (r + 1, c) in self.active_hits or (r - 1, c) in self.active_hits:
                for nr in (r + 1, r - 1):
                    nb = (nr, c)
                    if self._valid_target(nb):
                        candidates.append(nb)

        if candidates:
            return self.rng.choice(candidates)

        # Otherwise, fire at any untried neighbor of an active hit
        for cell in self.active_hits:
            for nb in self._neighbors(cell):
                if self._valid_target(nb):
                    candidates.append(nb)

        if candidates:
            return self.rng.choice(candidates)
        return None

    def _valid_target(self, cell):
        """A target is valid if in bounds and not already fired upon."""
        r, c = cell
        return (0 <= r < self.size and 0 <= c < self.size
                and cell not in self.shots)
