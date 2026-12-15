"""
test_engine.py — Unit tests for the additive engine methods.

These cover the new manual-placement, stats, difficulty-factory, Salvo, and
spectator behavior without touching the web layer. The graded benchmark path
is guarded by tests/smoke_test.py and the determinism test here.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from battleship.board import Board, Cell
from battleship.game import Game
from battleship.ships import SHIPS
from battleship.ai import make_ai, RandomAI, HuntTargetAI, ProbabilityAI


# ---------------------------------------------------------------------------
# Board.fire bounds guard
# ---------------------------------------------------------------------------

def test_fire_out_of_range():
    board = Board(size=10)
    for bad in [(-1, 0), (0, -1), (10, 0), (0, 10)]:
        with pytest.raises(ValueError):
            board.fire(*bad)


def test_fire_in_range_ok():
    board = Board(size=10)
    res = board.fire(0, 0)
    assert res["repeat"] is False


# ---------------------------------------------------------------------------
# Board.can_place bounds (manual-placement contract gap)
# ---------------------------------------------------------------------------

def test_can_place_rejects_off_board_anchor():
    """can_place must reject negative/oversized anchors, not wrap or raise."""
    board = Board(size=10)
    # negative anchors (would index from the grid end without the guard)
    assert board.can_place(3, -1, 0, True) is False
    assert board.can_place(3, 0, -1, False) is False
    # oversized anchors (would IndexError without the guard)
    assert board.can_place(3, 10, 0, True) is False
    assert board.can_place(3, 0, 10, False) is False
    # a legal in-board placement still succeeds
    assert board.can_place(3, 0, 0, True) is True


def test_place_player_ship_rejects_negative_coords():
    """place_player_ship surfaces off-board rejection for negative coords."""
    g = Game(place_player=False)
    res = g.place_player_ship("Cruiser", -1, 0, True)
    assert res == {"ok": False, "reason": "overlap_or_offboard"}


# ---------------------------------------------------------------------------
# Constructor: opt-in placement and seeded determinism
# ---------------------------------------------------------------------------

def test_empty_player_board():
    g = Game(place_player=False)
    assert g.player_board.ships == []
    assert g.placement_complete is False
    assert len(g.ai_board.ships) == 5


def test_default_constructor_places_both():
    g = Game(seed=5049)
    assert len(g.player_board.ships) == 5
    assert len(g.ai_board.ships) == 5
    assert g.placement_complete is True


def test_seeded_layout_is_deterministic():
    """The default seeded Game must reproduce the same layouts (ordering guard)."""
    def layout(g):
        return (
            sorted(tuple(sorted(s["cells"])) for s in g.player_board.ships),
            sorted(tuple(sorted(s["cells"])) for s in g.ai_board.ships),
        )
    assert layout(Game(seed=5049)) == layout(Game(seed=5049))


def test_seeded_layout_matches_pinned_baseline():
    """
    Pin the exact seed-5049 layouts so the additive-RNG-order claim is
    enforced: the constructor must keep drawing the player fleet first and the
    AI fleet second. Any change to the draw order (which would change the AI
    algorithms' reproducibility) breaks this test.
    """
    g = Game(seed=5049)

    def layout(board):
        return sorted(tuple(sorted(s["cells"])) for s in board.ships)

    expected_player = [
        ((0, 6), (0, 7), (0, 8), (0, 9)),
        ((1, 1), (1, 2), (1, 3)),
        ((1, 4), (1, 5), (1, 6)),
        ((2, 1), (2, 2), (2, 3), (2, 4), (2, 5)),
        ((9, 1), (9, 2)),
    ]
    expected_ai = [
        ((0, 7), (1, 7), (2, 7)),
        ((2, 1), (3, 1), (4, 1), (5, 1)),
        ((2, 4), (2, 5), (2, 6)),
        ((5, 8), (6, 8), (7, 8), (8, 8), (9, 8)),
        ((8, 4), (9, 4)),
    ]
    assert layout(g.player_board) == expected_player
    assert layout(g.ai_board) == expected_ai


# ---------------------------------------------------------------------------
# place_player_ship / auto_place_player / confirm_placement
# ---------------------------------------------------------------------------

def test_place_player_ship_legal():
    g = Game(place_player=False)
    res = g.place_player_ship("Carrier", 0, 0, True)
    assert res["ok"] is True
    assert res["ship"] == "Carrier"
    # place_ship returns (r, c) tuples; JSON serializes them as arrays
    assert res["cells"] == [(0, 0), (0, 1), (0, 2), (0, 3), (0, 4)]


def test_place_player_ship_rejections():
    g = Game(place_player=False)
    assert g.place_player_ship("Carrier", 0, 0, True)["ok"] is True
    # overlap
    assert g.place_player_ship("Battleship", 0, 1, True)["reason"] == "overlap_or_offboard"
    # off-board
    assert g.place_player_ship("Battleship", 9, 8, True)["reason"] == "overlap_or_offboard"
    # duplicate
    assert g.place_player_ship("Carrier", 5, 0, True)["reason"] == "already_placed"
    # unknown ship
    assert g.place_player_ship("Yacht", 2, 2, True)["reason"] == "unknown_ship"


def test_auto_place_after_partial():
    g = Game(place_player=False)
    g.place_player_ship("Carrier", 0, 0, True)
    g.auto_place_player()
    assert len(g.player_board.ships) == len(SHIPS)


def test_confirm_placement():
    g = Game(place_player=False)
    assert g.confirm_placement() is False
    g.auto_place_player()
    assert g.confirm_placement() is True
    assert g.placement_complete is True


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

def test_stats_all_zero_in_placement():
    g = Game(place_player=False)
    s = g.stats()
    assert s["player"] == {"shots": 0, "hits": 0, "misses": 0, "accuracy": 0.0}
    assert s["ai"] == {"shots": 0, "hits": 0, "misses": 0, "accuracy": 0.0}


def test_stats_after_hand_played():
    g = Game(place_player=False)
    g.auto_place_player()
    g.confirm_placement()
    # Fire at every cell of the AI board so stats are predictable.
    ship_cells = set()
    for s in g.ai_board.ships:
        ship_cells |= s["cells"]
    for r in range(10):
        for c in range(10):
            g.player_fire(r, c)
            if g.winner:
                break
        if g.winner:
            break
    s = g.stats()["player"]
    assert s["hits"] == sum(sh["size"] for sh in g.ai_board.ships)
    assert s["misses"] == s["shots"] - s["hits"]
    assert s["accuracy"] == round(100 * s["hits"] / s["shots"], 1)


# ---------------------------------------------------------------------------
# make_ai
# ---------------------------------------------------------------------------

def test_make_ai_mapping():
    assert isinstance(make_ai("easy"), RandomAI)
    assert isinstance(make_ai("medium"), HuntTargetAI)
    assert isinstance(make_ai("hard"), ProbabilityAI)
    assert isinstance(make_ai("unknown"), ProbabilityAI)
    assert isinstance(make_ai(), ProbabilityAI)


# ---------------------------------------------------------------------------
# Salvo
# ---------------------------------------------------------------------------

def _ready_game():
    g = Game(place_player=False)
    g.auto_place_player()
    g.confirm_placement()
    return g


def test_player_salvo_resolves_batch():
    g = _ready_game()
    out = g.player_salvo([(0, 0), (0, 1), (0, 2), (0, 3), (0, 4)])
    assert len(out["results"]) == 5
    for res in out["results"]:
        assert "row" in res and "col" in res and "result" in res


def test_player_salvo_skips_in_batch_duplicate():
    g = _ready_game()
    out = g.player_salvo([(0, 0), (0, 0), (0, 1)])
    # duplicate (0,0) fired only once
    coords = [(r["row"], r["col"]) for r in out["results"]]
    assert coords == [(0, 0), (0, 1)]


def test_salvo_size_shrinks_as_ships_sink():
    g = _ready_game()
    assert len(g.ai_board.remaining_ship_sizes()) == 5
    # sink one AI ship directly
    ship = g.ai_board.ships[0]
    for (r, c) in ship["cells"]:
        g.ai_board.fire(r, c)
    assert len(g.ai_board.remaining_ship_sizes()) == 4


def test_salvo_quota_capped_by_untried_cells():
    """
    Late game: the player's Salvo quota (ships afloat) must never exceed the
    number of enemy cells still untried, so a turn can always be completed.
    """
    g = _ready_game()
    # Fire at all but one enemy cell, keeping at least one ship afloat so the
    # ship-count quota (>= 1) would otherwise exceed the single legal target.
    last_cell = None
    for r in range(10):
        for c in range(10):
            if g.ai_board.all_sunk():
                break
            # leave exactly one untried cell that is NOT the last ship cell,
            # by stopping before the final untried cell
        if g.ai_board.all_sunk():
            break
    # Deterministically leave one untried cell: fire 99 cells, skip (9, 9).
    for r in range(10):
        for c in range(10):
            if (r, c) == (9, 9):
                continue
            if (r, c) not in g.ai_board.shots and not g.ai_board.all_sunk():
                g.ai_board.fire(r, c)
    if not g.ai_board.all_sunk():
        assert g.ai_board.untried_count() == 1
        # quota is capped at the single untried cell even if more ships afloat
        assert g.player_salvo_quota() == 1


def test_ai_salvo_probability_picks_top_density():
    g = _ready_game()
    ai = ProbabilityAI(size=10)
    n = 4
    density = ai.density_map()
    untried = ai.untried_cells()
    # the n highest density values among untried
    top_vals = sorted((density[r][c] for (r, c) in untried), reverse=True)[:n]
    out = g.ai_salvo(ai, n)
    coords = [(r["row"], r["col"]) for r in out["results"]]
    assert len(coords) == n
    assert len(set(coords)) == n           # distinct
    chosen_vals = sorted((density[r][c] for (r, c) in coords), reverse=True)
    assert chosen_vals == top_vals


def test_ai_salvo_hunt_target_distinct_and_clean():
    g = _ready_game()
    ai = HuntTargetAI(size=10)
    n = 5
    out = g.ai_salvo(ai, n)
    coords = [(r["row"], r["col"]) for r in out["results"]]
    assert len(coords) == n
    assert len(set(coords)) == n
    # exactly n shots recorded, no leftover provisional reservation
    assert len(ai.shots) == n


def test_ai_salvo_random_distinct_and_clean():
    g = _ready_game()
    ai = RandomAI(size=10)
    n = 5
    out = g.ai_salvo(ai, n)
    coords = [(r["row"], r["col"]) for r in out["results"]]
    assert len(set(coords)) == n
    assert len(ai.shots) == n


# ---------------------------------------------------------------------------
# Spectator
# ---------------------------------------------------------------------------

def test_ai_vs_ai_step_fires_and_records():
    g = Game(size=10)
    ai = ProbabilityAI(size=10)
    move = g.ai_vs_ai_step(ai, g.ai_board, loser_label="ai")
    assert "row" in move and "col" in move and "result" in move
    assert (move["row"], move["col"]) in ai.shots


def test_ai_vs_ai_step_sets_winner():
    g = Game(size=10)
    ai = ProbabilityAI(size=10)
    ship_cells = {(r, c) for s in g.ai_board.ships for (r, c) in s["cells"]}
    # Pre-fire every ship cell except the very last one directly on the board,
    # so the fleet is one hit away from sunk but not yet sunk.
    final_cell = next(iter(ship_cells))
    for (r, c) in ship_cells:
        if (r, c) != final_cell:
            g.ai_board.fire(r, c)
    assert not g.ai_board.all_sunk()
    assert g.winner is None

    # Constrain the attacker to exactly one legal move: the final ship cell.
    # Mark every other board cell as already tried, so choose_shot must return
    # final_cell and the helper's own fire is what sinks the fleet.
    for r in range(10):
        for c in range(10):
            if (r, c) != final_cell:
                ai.shots.add((r, c))
    move = g.ai_vs_ai_step(ai, g.ai_board, loser_label="ai")
    assert (move["row"], move["col"]) == final_cell
    assert g.ai_board.all_sunk()
    assert g.winner == "ai"
