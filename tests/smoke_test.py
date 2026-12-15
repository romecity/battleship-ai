"""
smoke_test.py — Quick sanity check that each AI can finish a game.
Run: python -m tests.smoke_test   (from project root)
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from battleship.ai import RandomAI, HuntTargetAI, ProbabilityAI
from battleship.game import play_ai_solitaire


def main():
    for ai_class in [RandomAI, HuntTargetAI, ProbabilityAI]:
        ai = ai_class()
        shots = play_ai_solitaire(ai, seed=5049)
        print(f"{ai.name:14s} finished in {shots} shots (seed 5049)")


if __name__ == "__main__":
    main()
