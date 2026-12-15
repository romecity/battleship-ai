# Battleship AI: 3D Web Game with Probabilistic Targeting

By Jerome Mack. Originally built as the final project for CS664 Artificial
Intelligence, Boston University MS Applied Data Science.

**Live demo: https://battleship-ai.onrender.com**
(Free hosting, so the first visit after it has been idle takes about a minute
to wake, then it is responsive.)

An AI that plays Battleship using probabilistic reasoning under uncertainty,
wrapped in a 3D browser game. The AI never sees the opponent's ships; it infers
where they are by counting, after every shot, all the ways the remaining ships
could still be placed given what it has learned so far.

Play against three opponents of increasing sophistication, with a live
probability heatmap that shows the AI's belief about where your ships are.

## What it demonstrates

- Reasoning and decision-making under uncertainty (belief over hidden state)
- Comparison of three agent strategies of increasing sophistication
- An agent that updates beliefs from percepts (hit / miss / sunk) and acts on them
- A clean separation between a dependency-free AI engine and the web layer
  built on top of it, with unit, integration, and HTTP tests

## Tech stack

- **AI + engine:** Python (standard library only), fully unit-tested
- **Backend:** FastAPI, with input validation, per-session locking, session
  eviction, and a health check
- **Frontend:** Three.js 3D scene (CDN, no build step), Web Audio sound
- **Benchmark:** 1000-game strategy comparison with matplotlib plots
- **Deploy:** Docker + Render (free tier), auto-deploy on push

## Project layout

```
battleship-ai/
├── battleship/              # Core AI + game engine (pure Python, no deps)
│   ├── board.py             # Board, ship placement, hit/miss/sunk logic
│   ├── ships.py             # Standard fleet (sizes 5,4,3,3,2)
│   ├── game.py              # Game orchestration + solitaire benchmark driver
│   └── ai/
│       ├── random_ai.py     # Baseline: fire at a random untried cell
│       ├── hunt_target.py   # Parity hunt, then target around hits
│       └── probability.py   # Probability-density targeting (the centerpiece)
├── benchmark/
│   ├── compare_strategies.py  # Runs N games per strategy, prints stats + plots
│   └── plots/                 # Generated comparison charts
├── api/
│   └── main.py              # FastAPI backend (serves the game + JSON API)
├── web/
│   ├── index.html           # 3D game page
│   ├── game3d.js            # Three.js ocean scene, interaction, heatmap
│   ├── sound.js             # Web Audio synthesized sound effects
│   └── style.css
├── tests/                   # Unit, integration, and HTTP checks
├── results/                 # Captured verification outputs
├── VERIFICATION.md          # Test/verification summary (reproduction steps)
├── requirements.txt
└── README.md                # This file
```

## Requirements

- Python 3.11+ (developed on 3.12)
- A modern web browser with WebGL (Chrome, Firefox, Safari, Edge)
- Internet access on first load (Three.js loads from a CDN)

## Setup

From inside the `battleship-ai` folder:

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt
```

The core AI engine and the benchmark use only the Python standard library.
`requirements.txt` only adds FastAPI and Uvicorn for the web interface.

## Running the web game

```bash
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.

How to play:
1. Place your fleet by clicking the board (or press **Auto-place**).
2. Pick a difficulty: Easy (Random), Medium (Hunt/Target), Hard (Probability).
3. Choose Classic or Salvo mode.
4. Click enemy water to fire. Hits, misses, and sinks have animations and sound.
5. Toggle **AI probability heatmap** to see the AI's belief about your fleet.
   On Hard, after each AI shot a panel explains why it chose that cell.
6. Try **AI vs AI** spectator mode to watch two strategies play each other.

## Running the AI benchmark (no browser needed)

This is the core experiment comparing the three strategies:

```bash
python -m benchmark.compare_strategies --games 1000
```

It prints a stats table (mean/median/min/max/std shots to win) and saves two
plots under `benchmark/plots/`.

## Running the tests

```bash
python -m pytest tests/              # unit + integration (34 tests)
python -m tests.smoke_test           # each AI finishes a game
python -m tests.test_salvo_completion
python tests/run_http_check.py       # API integration (starts/stops a server)
```

See `VERIFICATION.md` for the recorded outputs and what each check proves.

## Deploying to the cloud (optional, for a public demo)

The app is a standard FastAPI service and deploys to any Python host. Two paths
are included:

**Render (easiest, free tier):** push this project to a GitHub repo, then in
Render choose New -> Blueprint and point it at the repo. Render reads
`render.yaml` and runs:
```
build:  pip install -r requirements.txt
start:  uvicorn api.main:app --host 0.0.0.0 --port $PORT
health: /health
```
On the free tier the service sleeps when idle and wakes on the next request
(a few seconds cold start), which is fine for a portfolio demo.

**Docker (any container host):**
```bash
docker build -t battleship-ai .
docker run -p 8000:8000 battleship-ai
```
Then open http://localhost:8000 . The container reads `$PORT` if the platform
sets one, else defaults to 8000.

## Opponents

Each difficulty is a different AI strategy, presented as a themed opponent:

| Difficulty | Opponent | Strategy |
|-----------|----------|----------|
| Easy | Ensign Random | fires at random untried cells |
| Medium | Lieutenant Hunter | parity hunt, then target around hits |
| Hard | Admiral Bayes | probability-density targeting (belief over hidden ships) |

The probability heatmap and the per-shot reasoning readout are shown on Hard,
where Admiral Bayes exposes its belief map and explains each chosen shot.

## How the Probability AI works (short version)

For each enemy ship still afloat, the AI counts every legal position that ship
could occupy given the current board (a position is illegal if it overlaps a
known miss or a sunk cell). Each legal position adds 1 to every cell it covers.
The result is a density map: a cell's value is the number of ways a ship could
sit on it. The AI fires at the maximum-density cell. When it has an unresolved
hit, it only counts positions that cover that hit, which automatically
concentrates fire around damaged ships. This single rule produces both
systematic searching and focused finishing.
