"""
compare_strategies.py — Benchmark the three AI strategies.

Runs N solitaire games per strategy (each on the same set of seeds so the
comparison is fair) and reports:
  - mean, median, min, max, std of shots-to-win
  - a histogram comparing the distributions
  - a bar chart of mean shots

Run from project root:
    python -m benchmark.compare_strategies --games 1000
"""

import sys
import os
import argparse
import statistics

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from battleship.ai import RandomAI, HuntTargetAI, ProbabilityAI
from battleship.game import play_ai_solitaire


STRATEGIES = [
    ("Random", RandomAI),
    ("Hunt/Target", HuntTargetAI),
    ("Probability", ProbabilityAI),
]


def run_benchmark(num_games, base_seed=5049):
    """
    Run num_games per strategy. Each game g uses seed (base_seed + g) for the
    board, so every strategy faces the same fleet layouts.
    Returns {strategy_name: [shots, ...]}.
    """
    results = {name: [] for name, _ in STRATEGIES}
    seeds = [base_seed + g for g in range(num_games)]

    for name, ai_class in STRATEGIES:
        for seed in seeds:
            ai = ai_class()
            shots = play_ai_solitaire(ai, seed=seed)
            results[name].append(shots)
    return results


def summarize(results):
    """Print a summary table of the benchmark results."""
    print("\n" + "=" * 70)
    print(f"{'Strategy':<14}{'Mean':>8}{'Median':>8}{'Min':>6}{'Max':>6}{'Std':>8}")
    print("=" * 70)
    for name, _ in STRATEGIES:
        data = results[name]
        print(f"{name:<14}"
              f"{statistics.mean(data):>8.2f}"
              f"{statistics.median(data):>8.1f}"
              f"{min(data):>6}"
              f"{max(data):>6}"
              f"{statistics.pstdev(data):>8.2f}")
    print("=" * 70)


def make_plots(results, out_dir):
    """Create a histogram and a bar chart of the results."""
    try:
        import matplotlib
        matplotlib.use("Agg")   # headless
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not available — skipping plots.")
        return

    os.makedirs(out_dir, exist_ok=True)

    # Histogram of shot distributions
    plt.figure(figsize=(10, 6))
    for name, _ in STRATEGIES:
        plt.hist(results[name], bins=range(17, 101, 2), alpha=0.6, label=name)
    plt.xlabel("Shots to sink entire fleet")
    plt.ylabel("Number of games")
    plt.title("Battleship AI — Distribution of shots to win")
    plt.legend()
    plt.tight_layout()
    hist_path = os.path.join(out_dir, "shots_histogram.png")
    plt.savefig(hist_path, dpi=120)
    plt.close()
    print(f"Saved {hist_path}")

    # Bar chart of mean shots
    plt.figure(figsize=(8, 6))
    names = [name for name, _ in STRATEGIES]
    means = [statistics.mean(results[name]) for name in names]
    bars = plt.bar(names, means, color=["#c0392b", "#e67e22", "#27ae60"])
    for bar, m in zip(bars, means):
        plt.text(bar.get_x() + bar.get_width() / 2, m + 0.5,
                 f"{m:.1f}", ha="center")
    plt.ylabel("Mean shots to win")
    plt.title("Battleship AI — Mean shots to win (lower is better)")
    plt.tight_layout()
    bar_path = os.path.join(out_dir, "mean_shots_bar.png")
    plt.savefig(bar_path, dpi=120)
    plt.close()
    print(f"Saved {bar_path}")


def main():
    parser = argparse.ArgumentParser(description="Benchmark Battleship AIs")
    parser.add_argument("--games", type=int, default=500,
                        help="Number of games per strategy (default 500)")
    parser.add_argument("--seed", type=int, default=5049,
                        help="Base random seed (default 5049)")
    args = parser.parse_args()

    print(f"Running {args.games} games per strategy (base seed {args.seed})...")
    results = run_benchmark(args.games, base_seed=args.seed)
    summarize(results)

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plots")
    make_plots(results, out_dir)


if __name__ == "__main__":
    main()
