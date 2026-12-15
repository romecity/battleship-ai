"""
main.py - FastAPI backend for the Battleship AI web game.

Modes
-----
Classic Human vs AI (default): manual ship placement, one shot per turn, with
a selectable AI difficulty (easy/medium/hard).
Salvo Human vs AI: each turn the active side fires a batch of shots equal to
the number of its own ships still afloat.
AI vs AI spectator: two selectable-difficulty AIs play automatically.

Endpoints
---------
GET  /health                  -> liveness probe
POST /api/new                 -> start a game (difficulty, mode), placement phase
POST /api/place               -> place one player ship (placement phase)
POST /api/autoplace           -> random-fill the player fleet
POST /api/confirm             -> lock placement, enter battle phase
POST /api/fire                -> Classic: human fires one shot, AI replies
POST /api/salvo               -> Salvo: human fires a batch, AI replies with a batch
GET  /api/heatmap/{id}        -> AI probability density map (Hard only)
GET  /api/state/{id}          -> full current game state
POST /api/spectate/new        -> start an AI vs AI game
POST /api/spectate/step       -> advance one spectator turn
GET  /api/spectate/state/{id} -> current spectator state

All errors are normalized to {"error": {"code", "message"}} by the exception
handlers below.
"""

import logging
import os
import secrets
import sys
import threading
import time

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, conint
from starlette.exceptions import HTTPException as StarletteHTTPException

# Make the battleship package importable when run from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from battleship.ai import make_ai
from battleship.board import Cell
from battleship.game import Game

app = FastAPI(title="Battleship AI", version="2.0")

# Board dimension. Defined above the request models because the coordinate
# constraint below is evaluated at class-body definition time.
SIZE = 10

log = logging.getLogger("uvicorn.error")


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
# strict=True so a JSON float (5.0) or numeric string ("5") is rejected rather
# than coerced; a non-integer coordinate never reaches board state.
Coord = conint(ge=0, le=SIZE - 1, strict=True)


class NewGameRequest(BaseModel):
    difficulty: str = "hard"       # easy | medium | hard (default hard)
    mode: str = "classic"          # classic | salvo (default classic)


class PlaceRequest(BaseModel):
    game_id: str
    ship: str
    row: Coord
    col: Coord
    horizontal: bool


class ConfirmRequest(BaseModel):
    game_id: str


class AutoPlaceRequest(BaseModel):
    game_id: str


class FireRequest(BaseModel):
    game_id: str
    row: Coord
    col: Coord


class SalvoCell(BaseModel):
    row: Coord
    col: Coord


class SalvoRequest(BaseModel):
    game_id: str
    # Bounded so an oversized body is rejected at parse time (before the
    # exact-count check), not fully materialized into models. A Salvo turn
    # can never exceed the fleet size (SIZE ships max on a SIZE-cell board;
    # the real fleet is 5), so SIZE is a safe, generous upper bound.
    cells: list[SalvoCell] = Field(max_length=SIZE)


class SpectateRequest(BaseModel):
    diff_a: str = "hard"
    diff_b: str = "medium"


class SpectateStepRequest(BaseModel):
    game_id: str


# ---------------------------------------------------------------------------
# Normalized error envelope
# ---------------------------------------------------------------------------

def _error(code, message):
    return JSONResponse(status_code=code,
                        content={"error": {"code": code, "message": message}})


@app.exception_handler(RequestValidationError)
def _validation_handler(request, exc):
    msg = "; ".join(f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors())
    return _error(422, msg or "invalid request")


@app.exception_handler(StarletteHTTPException)
def _http_handler(request, exc):
    return _error(exc.status_code, str(exc.detail))


@app.exception_handler(Exception)
def _catch_all_handler(request, exc):
    log.exception("unhandled error at %s", getattr(request, "url", "?"))
    return _error(500, "internal server error")


# ---------------------------------------------------------------------------
# Session store with lazy eviction
# ---------------------------------------------------------------------------

class SessionStore:
    """
    In-memory game store with bounded size and idle eviction.

    Each entry is a dict carrying the Game, the AI(s), difficulty/mode, and a
    last_seen timestamp. Eviction runs lazily on access: idle entries older
    than MAX_IDLE_SECONDS are dropped, then the oldest entries are dropped
    until at or under MAX_GAMES. A freshly created game is always the most
    recently touched, so active play is never the eviction victim.

    The store dict itself needs no lock: uvicorn runs synchronous `def`
    handlers in a threadpool, the dict mutations are single statements under
    the GIL, and evict() iterates a snapshot and uses pop(key, None), so it
    tolerates a concurrently removed key. Each entry additionally carries its
    own threading.Lock ("lock"); a mutating endpoint holds that lock across
    the whole validate -> player-mutation -> AI-reply -> turn-update ->
    serialize sequence so two concurrent requests against the same session
    cannot both validate against the same pre-move board or advance one side
    twice. Different sessions never contend because the lock is per entry.

    Session IDs are full-length high-entropy tokens (secrets.token_urlsafe),
    so an ID is an unguessable capability rather than a 32-bit handle, and
    create() retries on the (astronomically unlikely) collision so a new game
    never silently overwrites a live one. This is the capability layer for the
    anonymous API; a public deploy should still add TLS and rate limiting at
    the edge, which is out of scope for this in-memory store.
    """

    MAX_GAMES = 200
    MAX_IDLE_SECONDS = 1800   # 30 minutes

    def __init__(self):
        self._items = {}

    def create(self, **entry):
        entry["last_seen"] = time.time()
        entry["lock"] = threading.Lock()
        while True:
            game_id = secrets.token_urlsafe(16)
            if game_id not in self._items:
                break
        self._items[game_id] = entry
        self.evict()
        return game_id

    def get(self, game_id):
        """
        Return a live (non-expired) entry or None. Expiry is checked *before*
        refreshing last_seen so an idle session cannot be revived by access;
        an entry past MAX_IDLE_SECONDS is dropped and reported as missing.
        """
        entry = self._items.get(game_id)
        if entry is None:
            return None
        if time.time() - entry.get("last_seen", 0) > self.MAX_IDLE_SECONDS:
            self._items.pop(game_id, None)
            return None
        return entry

    def touch(self, game_id):
        entry = self._items.get(game_id)
        if entry is not None:
            entry["last_seen"] = time.time()

    def evict(self):
        now = time.time()
        for key, entry in list(self._items.items()):
            if now - entry.get("last_seen", now) > self.MAX_IDLE_SECONDS:
                self._items.pop(key, None)
        if len(self._items) > self.MAX_GAMES:
            ordered = sorted(self._items.items(),
                             key=lambda kv: kv[1].get("last_seen", 0))
            overflow = len(self._items) - self.MAX_GAMES
            for key, _ in ordered[:overflow]:
                self._items.pop(key, None)

    def __len__(self):
        return len(self._items)

    def __contains__(self, game_id):
        return game_id in self._items


store = SessionStore()


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def serialize_board(board, reveal):
    """
    Return a 2D list of cell codes for the frontend.
    reveal=True shows ships (own board); reveal=False hides un-hit ships.
    """
    grid = []
    for r in range(board.size):
        row = []
        for c in range(board.size):
            cell = board.grid[r][c]
            if not reveal and cell == Cell.SHIP:
                row.append(".")       # hide un-hit ships
            else:
                row.append(cell.value)
        grid.append(row)
    return grid


def serialize_ships(board):
    """Return ship placements (for drawing a fleet)."""
    return [
        {
            "name": ship["name"],
            "size": ship["size"],
            "cells": sorted(list(ship["cells"])),
            "sunk": ship["hits"] == ship["cells"],
        }
        for ship in board.ships
    ]


def _require(game_id):
    """Return a Human-vs-AI entry or raise 404 (spectator IDs are rejected)."""
    entry = store.get(game_id)
    if entry is None or entry.get("spectator"):
        raise HTTPException(status_code=404, detail="Game not found")
    store.touch(game_id)
    store.evict()
    return entry


def game_state(game_id, entry=None):
    """Full Human-vs-AI state. stats/phase are always present."""
    if entry is None:
        entry = store.get(game_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Game not found")
    game = entry["game"]
    ai = entry["ai"]
    difficulty = entry["difficulty"]
    mode = entry["mode"]
    if game.winner:
        phase = "over"
    elif game.placement_complete:
        phase = "battle"
    else:
        phase = "placement"
    return {
        "game_id": game_id,
        "phase": phase,
        "difficulty": difficulty,
        "mode": mode,
        "heatmap_available": difficulty == "hard",
        "player_board": serialize_board(game.player_board, reveal=True),
        "player_ships": serialize_ships(game.player_board),
        "ai_board": serialize_board(game.ai_board, reveal=False),
        "winner": game.winner,
        "ai_remaining_sizes": getattr(ai, "remaining_sizes", []),
        "player_salvo_size": game.player_salvo_quota(),
        "ai_salvo_size": game.ai_salvo_quota(),
        "stats": game.stats(),
    }


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

def _normalize_difficulty(value):
    """Map a requested difficulty to the label make_ai actually resolves.

    Unknown values resolve to ProbabilityAI (hard), so the stored/displayed
    label matches the AI that is really running.
    """
    diff = str(value).lower()
    return diff if diff in ("easy", "medium", "hard") else "hard"


@app.get("/health")
def health():
    """Cheap, dependency-free liveness probe (no session access)."""
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Human vs AI: new / placement / confirm
# ---------------------------------------------------------------------------

@app.post("/api/new")
def new_game(req: NewGameRequest):
    """Start a new Human vs AI game in the placement phase."""
    game = Game(size=SIZE, place_player=False)
    difficulty = _normalize_difficulty(req.difficulty)
    ai = make_ai(difficulty, size=SIZE)
    mode = "salvo" if str(req.mode).lower() == "salvo" else "classic"
    game_id = store.create(game=game, ai=ai, difficulty=difficulty, mode=mode)
    return game_state(game_id, store.get(game_id))


@app.post("/api/place")
def place(req: PlaceRequest):
    """Place one named player ship during the placement phase."""
    entry = _require(req.game_id)
    with entry["lock"]:
        game = entry["game"]
        if game.placement_complete:
            raise HTTPException(status_code=400, detail="placement locked")
        result = game.place_player_ship(req.ship, req.row, req.col,
                                        req.horizontal)
        if not result["ok"]:
            raise HTTPException(status_code=400, detail=result["reason"])
        return game_state(req.game_id, entry)


@app.post("/api/autoplace")
def autoplace(req: AutoPlaceRequest):
    """Random-fill the player's fleet, discarding any partial placement."""
    entry = _require(req.game_id)
    with entry["lock"]:
        game = entry["game"]
        if game.placement_complete:
            raise HTTPException(status_code=400, detail="placement locked")
        game.auto_place_player()
        return game_state(req.game_id, entry)


@app.post("/api/confirm")
def confirm(req: ConfirmRequest):
    """Lock placement and enter the battle phase."""
    entry = _require(req.game_id)
    with entry["lock"]:
        game = entry["game"]
        if not game.confirm_placement():
            raise HTTPException(status_code=400, detail="place all 5 ships")
        return game_state(req.game_id, entry)


# ---------------------------------------------------------------------------
# Human vs AI: Classic fire
# ---------------------------------------------------------------------------

@app.post("/api/fire")
def fire(req: FireRequest):
    """Classic: human fires one shot at the AI board; AI replies."""
    entry = _require(req.game_id)
    with entry["lock"]:
        game = entry["game"]
        ai = entry["ai"]
        if not game.placement_complete:
            raise HTTPException(status_code=400,
                                detail="place your ships first")
        if game.winner is not None:
            raise HTTPException(status_code=400, detail="game already over")
        if entry["mode"] != "classic":
            raise HTTPException(status_code=400, detail="not a classic game")

        player_result = game.player_fire(req.row, req.col)
        if player_result["repeat"]:
            raise HTTPException(status_code=400,
                                detail="cell already fired upon")

        ai_move = game.ai_fire(ai) if game.winner is None else None

        # Attach a human-readable explanation of the AI's reasoning when the
        # opponent is the probability AI (Hard). This surfaces the belief model
        # for the demo/writeup without affecting the algorithm.
        if ai_move is not None and hasattr(ai, "explain_shot"):
            ai_move["explanation"] = ai.explain_shot(ai_move["row"],
                                                     ai_move["col"])

        state = game_state(req.game_id, entry)
        state["player_result"] = player_result
        state["ai_move"] = ai_move
        return state


# ---------------------------------------------------------------------------
# Human vs AI: Salvo fire
# ---------------------------------------------------------------------------

@app.post("/api/salvo")
def salvo(req: SalvoRequest):
    """Salvo: human fires a batch; AI replies with its own batch."""
    entry = _require(req.game_id)
    with entry["lock"]:
        game = entry["game"]
        ai = entry["ai"]
        if not game.placement_complete:
            raise HTTPException(status_code=400,
                                detail="place your ships first")
        if game.winner is not None:
            raise HTTPException(status_code=400, detail="game already over")
        if entry["mode"] != "salvo":
            raise HTTPException(status_code=400, detail="not a salvo game")

        # Validate the whole batch before mutating the board: it must be
        # exactly `expected` cells, all distinct, none previously fired. A
        # partially valid batch is rejected rather than landing fewer new
        # shots than ships afloat. `expected` is capped by the number of
        # enemy cells still untried, so a late-game turn with fewer legal
        # targets than ships afloat stays completable (no stall).
        expected = game.player_salvo_quota()
        cells = [(c.row, c.col) for c in req.cells]
        if len(cells) != expected:
            raise HTTPException(status_code=400,
                                detail=f"expected {expected} shots")
        if len(set(cells)) != expected:
            raise HTTPException(status_code=400,
                                detail="salvo has duplicate cells")
        already = [(r, c) for (r, c) in cells if (r, c) in game.ai_board.shots]
        if already:
            raise HTTPException(status_code=400,
                                detail="salvo includes already-fired cells")

        player_salvo = game.player_salvo(cells)

        ai_salvo = None
        if game.winner is None:
            ai_n = game.ai_salvo_quota()
            ai_salvo = game.ai_salvo(ai, ai_n)

        state = game_state(req.game_id, entry)
        state["player_salvo"] = player_salvo
        state["ai_salvo"] = ai_salvo
        return state


# ---------------------------------------------------------------------------
# Heatmap and state
# ---------------------------------------------------------------------------

@app.get("/api/heatmap/{game_id}")
def heatmap(game_id: str):
    """AI probability density map. Uniform zeros for Easy/Medium (no density)."""
    entry = _require(game_id)
    # Read under the per-session lock so the density is computed from a
    # consistent board snapshot, never mid-mutation during a concurrent fire.
    with entry["lock"]:
        ai = entry["ai"]
        if not hasattr(ai, "density_map"):
            return {
                "available": False,
                "density": [[0] * SIZE for _ in range(SIZE)],
                "normalized": [[0.0] * SIZE for _ in range(SIZE)],
                "max": 0,
            }
        density = ai.density_map()
        flat = [v for row in density for v in row]
        mx = max(flat) if flat else 1
        mx = mx or 1
        normalized = [[density[r][c] / mx for c in range(SIZE)]
                      for r in range(SIZE)]
        return {"available": True, "density": density,
                "normalized": normalized, "max": mx}


@app.get("/api/state/{game_id}")
def state(game_id: str):
    entry = _require(game_id)
    # Serialize under the lock so a concurrent fire can't be observed as a
    # player shot without the matching AI reply (a half-applied turn).
    with entry["lock"]:
        return game_state(game_id, entry)


# ---------------------------------------------------------------------------
# AI vs AI spectator
# ---------------------------------------------------------------------------

def spectator_state(game_id, entry=None):
    """Serialize a spectator game: both fleets revealed."""
    if entry is None:
        entry = store.get(game_id)
        if entry is None:
            raise HTTPException(status_code=404,
                                detail="Spectator game not found")
    game = entry["game"]
    winner = game.winner
    winner_label = None
    if winner == "ai":
        winner_label = "A wins"       # A fires at ai_board; A sank B
    elif winner == "player":
        winner_label = "B wins"       # B fires at player_board; B sank A
    return {
        "game_id": game_id,
        "spectator": True,
        "board_a": serialize_board(game.player_board, reveal=True),
        "board_b": serialize_board(game.ai_board, reveal=True),
        "ships_a": serialize_ships(game.player_board),
        "ships_b": serialize_ships(game.ai_board),
        "turn": entry["turn"],
        "winner": winner,
        "winner_label": winner_label,
        "diff_a": entry["diff_a"],
        "diff_b": entry["diff_b"],
        "stats": game.stats(),
    }


def _require_spectator(game_id):
    entry = store.get(game_id)
    if entry is None or not entry.get("spectator"):
        raise HTTPException(status_code=404, detail="Spectator game not found")
    store.touch(game_id)
    store.evict()
    return entry


@app.post("/api/spectate/new")
def spectate_new(req: SpectateRequest):
    """Start an AI vs AI spectator game (both fleets placed)."""
    game = Game(size=SIZE)
    # Normalize the stored label to the difficulty actually resolved by
    # make_ai, so the displayed diff can never disagree with the running AI
    # (an unknown value resolves to and is labeled "hard").
    diff_a = _normalize_difficulty(req.diff_a)
    diff_b = _normalize_difficulty(req.diff_b)
    ai_a = make_ai(diff_a, size=SIZE)
    ai_b = make_ai(diff_b, size=SIZE)
    game_id = store.create(
        game=game, spectator=True, ai_a=ai_a, ai_b=ai_b,
        diff_a=diff_a, diff_b=diff_b, turn="A",
    )
    return spectator_state(game_id, store.get(game_id))


@app.post("/api/spectate/step")
def spectate_step(req: SpectateStepRequest):
    """Advance one spectator turn (A fires, then B, alternating)."""
    entry = _require_spectator(req.game_id)
    with entry["lock"]:
        game = entry["game"]
        if game.winner is not None:
            raise HTTPException(status_code=400, detail="game over")

        if entry["turn"] == "A":
            last_move = game.ai_vs_ai_step(entry["ai_a"], game.ai_board,
                                           loser_label="ai")
            last_side = "A"
            entry["turn"] = "B"
        else:
            last_move = game.ai_vs_ai_step(entry["ai_b"], game.player_board,
                                           loser_label="player")
            last_side = "B"
            entry["turn"] = "A"

        state = spectator_state(req.game_id, entry)
        state["last_move"] = last_move
        state["last_side"] = last_side
        return state


@app.get("/api/spectate/state/{game_id}")
def spectate_state(game_id: str):
    entry = _require_spectator(game_id)
    # Read under the lock so a concurrent step is never observed half-applied
    # (a recorded shot before the attacker AI's belief update completes).
    with entry["lock"]:
        return spectator_state(game_id, entry)


# ---------------------------------------------------------------------------
# Serve the frontend (static files in ../web)
# ---------------------------------------------------------------------------

WEB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


@app.get("/")
def index():
    return FileResponse(os.path.join(WEB_DIR, "index.html"))


# Mount static assets (css, js) under /static
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
