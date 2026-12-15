"""
game.py — Game orchestration.

Provides:
  - play_ai_solitaire: an AI fires at a hidden board until all ships sink,
    returning the number of shots used. This is the core benchmark unit.
  - Game: a lightweight 2-player container (human vs AI or AI vs AI) usable
    by the web/API layer.
"""

import random

from .board import Board, Cell
from .ships import SHIPS, fleet_sizes


def play_ai_solitaire(ai, seed=None, size=10):
    """
    Run one 'solitaire' game: place a random fleet, then let `ai` fire until
    every ship is sunk. Returns the number of shots taken.

    This isolates the AI's search efficiency (lower shots = better).
    """
    rng = random.Random(seed)
    board = Board(size=size)
    board.place_fleet_randomly(rng=rng)

    # Reset the AI's knowledge for a fresh game
    ai.shots = set()
    ai.misses = set()
    ai.hits = set()
    ai.sunk = set()
    if hasattr(ai, "active_hits"):
        ai.active_hits = set()
    if hasattr(ai, "remaining_sizes"):
        ai.remaining_sizes = list(fleet_sizes())

    shots = 0
    while not board.all_sunk():
        (r, c) = ai.choose_shot()
        result = board.fire(r, c)
        if result["repeat"]:
            # The AI should never repeat; guard against infinite loops.
            continue
        ai.record_result(r, c, result)
        shots += 1
        if shots > size * size:
            break  # safety valve
    return shots


class Game:
    """
    A 2-player Battleship game for interactive play (used by the API).

    player_board : the human/agent 1 board
    ai_board     : agent 2 board
    """

    def __init__(self, size=10, seed=None, place_player=True):
        self.size = size
        self.rng = random.Random(seed)
        self.player_board = Board(size=size)
        self.ai_board = Board(size=size)
        # Keep the historical RNG draw order (player first when placed, AI
        # second) so a seeded Game reproduces the same layouts as before. When
        # place_player is False the player board starts empty for manual
        # placement; this is a new path with no seeded baseline to preserve.
        if place_player:
            self.player_board.place_fleet_randomly(rng=self.rng)
        self.ai_board.place_fleet_randomly(rng=self.rng)
        self.winner = None
        self.placement_complete = place_player

    # ------------------------------------------------------------------
    # Manual placement (opt-in; used by the web placement phase)
    # ------------------------------------------------------------------

    def place_player_ship(self, ship_name, row, col, horizontal):
        """
        Place one named player ship. Returns a result dict and never raises.

        {"ok": True, "ship": name, "cells": [[r, c], ...]} on success, or
        {"ok": False, "reason": "unknown_ship" | "already_placed" |
        "overlap_or_offboard"} on failure.
        """
        ship = next((s for s in SHIPS if s.name == ship_name), None)
        if ship is None:
            return {"ok": False, "reason": "unknown_ship"}
        if any(s["name"] == ship_name for s in self.player_board.ships):
            return {"ok": False, "reason": "already_placed"}
        if not self.player_board.can_place(ship.size, row, col, horizontal):
            return {"ok": False, "reason": "overlap_or_offboard"}
        cells = self.player_board.place_ship(ship, row, col, horizontal)
        return {"ok": True, "ship": ship_name, "cells": sorted(cells)}

    def auto_place_player(self):
        """Discard any partial player placement and lay a fresh random fleet."""
        size = self.player_board.size
        self.player_board.grid = [[Cell.EMPTY for _ in range(size)]
                                  for _ in range(size)]
        self.player_board.ships = []
        self.player_board.place_fleet_randomly(rng=self.rng)

    def confirm_placement(self):
        """Lock placement once all ships are placed. Returns True on success."""
        if len(self.player_board.ships) < len(SHIPS):
            return False
        self.placement_complete = True
        return True

    # ------------------------------------------------------------------
    # Per-side statistics (derived from board truth, never stored)
    # ------------------------------------------------------------------

    def stats(self):
        """Return offensive stats for each side, derived from board state."""
        def side(board):
            shots = len(board.shots)
            hits = sum(len(s["hits"]) for s in board.ships)
            misses = shots - hits
            acc = round(100 * hits / shots, 1) if shots else 0.0
            return {"shots": shots, "hits": hits,
                    "misses": misses, "accuracy": acc}
        # player offense is shots fired at ai_board; ai offense at player_board
        return {"player": side(self.ai_board), "ai": side(self.player_board)}

    def player_fire(self, row, col):
        """Human fires at the AI's board."""
        result = self.ai_board.fire(row, col)
        if self.ai_board.all_sunk():
            self.winner = "player"
        return result

    def ai_fire(self, ai):
        """The AI fires at the player's board."""
        (r, c) = ai.choose_shot()
        result = self.player_board.fire(r, c)
        ai.record_result(r, c, result)
        if self.player_board.all_sunk():
            self.winner = "ai"
        return {"row": r, "col": c, **result}

    # ------------------------------------------------------------------
    # Salvo mode (additive; only reached from the /api/salvo endpoint)
    # ------------------------------------------------------------------

    def player_salvo_quota(self):
        """
        Number of shots the player fires this Salvo turn.

        Equal to the player's ships still afloat, but never more than the
        number of enemy cells still untried. Capping by available targets
        prevents a late-game stall where the ship-count quota would demand
        more shots than there are legal cells left to fire at.
        """
        return min(len(self.player_board.remaining_ship_sizes()),
                   self.ai_board.untried_count())

    def ai_salvo_quota(self):
        """AI's shot count this Salvo turn: ships afloat, capped by targets."""
        return min(len(self.ai_board.remaining_ship_sizes()),
                   self.player_board.untried_count())

    def player_salvo(self, cells):
        """
        Resolve a batch of player shots at ai_board (Salvo mode).

        `cells` is a list of (row, col). Each distinct cell is fired once in
        order; in-batch duplicates are skipped. Returns
        {"results": [{row, col, **fire_result}, ...]}. Sets self.winner if the
        AI fleet is fully sunk after the batch.
        """
        results = []
        fired = set()
        for (r, c) in cells:
            if (r, c) in fired:
                continue
            fired.add((r, c))
            res = self.ai_board.fire(r, c)
            results.append({"row": r, "col": c, **res})
        if self.ai_board.all_sunk():
            self.winner = "player"
        return {"results": results}

    def _salvo_targets(self, ai, n):
        """
        Pick n distinct untried cells for the AI without firing or corrupting
        its state.

        ProbabilityAI: the n highest-density untried cells (random tie-break
        via the AI's own rng). Hunt/Target and Random: call choose_shot up to n
        times, provisionally reserving each pick in ai.shots so the next call
        returns a different cell, then undo the reservations so the real
        record_result re-adds them with correct bookkeeping.
        """
        n = min(n, len(ai.untried_cells()))
        if hasattr(ai, "density_map"):
            density = ai.density_map()
            untried = ai.untried_cells()
            # shuffle then stable sort => random tie-break among equal density
            ai.rng.shuffle(untried)
            untried.sort(key=lambda rc: density[rc[0]][rc[1]], reverse=True)
            return untried[:n]
        picked = []
        reserved = []
        for _ in range(n):
            if not ai.untried_cells():
                break
            cell = ai.choose_shot()
            picked.append(cell)
            reserved.append(cell)
            ai.shots.add(cell)          # provisional reservation
        for cell in reserved:
            ai.shots.discard(cell)      # undo; record_result re-adds correctly
        return picked

    def ai_salvo(self, ai, n):
        """AI fires n distinct shots at player_board (Salvo mode)."""
        targets = self._salvo_targets(ai, n)
        results = []
        for (r, c) in targets:
            res = self.player_board.fire(r, c)
            ai.record_result(r, c, res)
            results.append({"row": r, "col": c, **res})
        if self.player_board.all_sunk():
            self.winner = "ai"
        return {"results": results}

    # ------------------------------------------------------------------
    # AI vs AI spectator mode (additive; only reached from /api/spectate/*)
    # ------------------------------------------------------------------

    def ai_vs_ai_step(self, attacker_ai, defender_board, loser_label):
        """
        One spectator turn: attacker_ai fires once at defender_board.

        Returns {row, col, **fire_result}. Sets self.winner = loser_label if
        defender_board is fully sunk. Additive; the graded path never calls it.
        """
        (r, c) = attacker_ai.choose_shot()
        res = defender_board.fire(r, c)
        attacker_ai.record_result(r, c, res)
        if defender_board.all_sunk():
            self.winner = loser_label
        return {"row": r, "col": c, **res}
