"""
test_salvo_completion.py — Prove Salvo mode always completes.

The concern: the player's salvo quota = ships afloat, which late in the game
could exceed the number of enemy cells still untried, stalling the game.
The fix caps the quota by untried cells. These tests drive full Salvo games
to completion for all three AI difficulties and assert the quota is always
legal (never exceeds available targets).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from battleship.game import Game
from battleship.ai import RandomAI, HuntTargetAI, ProbabilityAI


def _play_full_salvo(ai, seed):
    """
    Drive a Salvo game to completion. The 'player' here fires at the AI board
    using a simple sweep so we exercise the quota logic, and the AI fires back.
    Returns the number of turns. Asserts the quota is always legal.
    """
    game = Game(size=10, seed=seed)   # both fleets placed, classic layout
    turns = 0
    max_turns = 200  # safety valve; a correct game ends well under this

    while game.winner is None and turns < max_turns:
        # ---- player salvo ----
        quota = game.player_salvo_quota()
        # The quota must never exceed the enemy cells still untried.
        assert quota <= game.ai_board.untried_count(), (
            f"player quota {quota} exceeds untried "
            f"{game.ai_board.untried_count()}"
        )
        if quota == 0:
            break
        # Choose `quota` distinct untried enemy cells (row-major sweep).
        targets = [
            (r, c)
            for r in range(game.size)
            for c in range(game.size)
            if (r, c) not in game.ai_board.shots
        ][:quota]
        game.player_salvo(targets)
        if game.winner is not None:
            break

        # ---- AI salvo ----
        ai_quota = game.ai_salvo_quota()
        assert ai_quota <= game.player_board.untried_count()
        if ai_quota > 0:
            game.ai_salvo(ai, ai_quota)
        turns += 1

    assert game.winner is not None, "Salvo game did not finish"
    return turns


def test_salvo_completes_random():
    _play_full_salvo(RandomAI(), seed=5049)


def test_salvo_completes_hunt_target():
    _play_full_salvo(HuntTargetAI(), seed=5049)


def test_salvo_completes_probability():
    _play_full_salvo(ProbabilityAI(), seed=5049)


def test_salvo_quota_never_exceeds_targets_many_seeds():
    """Across many seeds, the player quota stays within available targets."""
    for seed in range(5049, 5069):
        _play_full_salvo(ProbabilityAI(), seed=seed)


if __name__ == "__main__":
    for name, ai in [("Random", RandomAI()),
                     ("Hunt/Target", HuntTargetAI()),
                     ("Probability", ProbabilityAI())]:
        t = _play_full_salvo(ai, seed=5049)
        print(f"Salvo vs {name:12s} finished in {t} turns (seed 5049)")
    print("All salvo-completion checks passed.")
