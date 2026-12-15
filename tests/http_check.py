"""
http_check.py — End-to-end HTTP integration check against a live server.

Starts nothing itself. Expects a uvicorn server at 127.0.0.1:8000. Exits 0 and
prints "ALL HTTP CHECKS PASSED" when every assertion holds, otherwise raises.

Run (from the project dir, with the server already running):
    ../.venv/bin/python tests/http_check.py
"""

import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def _req(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data,
                                 headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode()
            ctype = resp.headers.get("Content-Type", "")
            parsed = json.loads(raw) if "application/json" in ctype else raw
            return resp.status, parsed
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def assert_error_envelope(body, code):
    check(isinstance(body, dict) and "error" in body, f"missing error envelope: {body}")
    check(body["error"]["code"] == code, f"expected code {code}, got {body}")
    check("message" in body["error"], f"missing message: {body}")


def main():
    # --- health ---
    status, body = _req("GET", "/health")
    check(status == 200 and body == {"status": "ok"}, f"/health bad: {status} {body}")

    # --- new game (hard, classic) ---
    status, body = _req("POST", "/api/new", {"difficulty": "hard"})
    check(status == 200, f"/api/new failed: {status} {body}")
    gid = body["game_id"]
    check(body["phase"] == "placement", f"expected placement phase: {body}")
    check(body["heatmap_available"] is True, "hard should allow heatmap")
    check(body["mode"] == "classic", "default mode should be classic")

    # --- new game with no body (defaults) ---
    status, body = _req("POST", "/api/new", {})
    check(status == 200 and body["difficulty"] == "hard", f"default new failed: {body}")

    # --- place / autoplace / confirm / fire / heatmap flow (hard) ---
    status, body = _req("POST", "/api/place",
                        {"game_id": gid, "ship": "Carrier",
                         "row": 0, "col": 0, "horizontal": True})
    check(status == 200, f"place failed: {status} {body}")
    check(len(body["player_ships"]) == 1, f"ship not placed: {body}")

    # firing before confirm -> 400
    status, body = _req("POST", "/api/fire", {"game_id": gid, "row": 0, "col": 0})
    check(status == 400, f"fire before placement should 400: {status} {body}")
    assert_error_envelope(body, 400)

    # autoplace then confirm
    status, body = _req("POST", "/api/autoplace", {"game_id": gid})
    check(status == 200 and len(body["player_ships"]) == 5, f"autoplace failed: {body}")
    status, body = _req("POST", "/api/confirm", {"game_id": gid})
    check(status == 200 and body["phase"] == "battle", f"confirm failed: {body}")

    # fire one shot
    status, body = _req("POST", "/api/fire", {"game_id": gid, "row": 5, "col": 5})
    check(status == 200, f"fire failed: {status} {body}")
    for key in ("player_result", "ai_move", "stats", "phase"):
        check(key in body, f"fire response missing {key}: {body}")

    # already-fired -> 400
    status, body = _req("POST", "/api/fire", {"game_id": gid, "row": 5, "col": 5})
    check(status == 400, f"repeat fire should 400: {status} {body}")
    assert_error_envelope(body, 400)

    # heatmap (hard) -> available true
    status, body = _req("GET", f"/api/heatmap/{gid}")
    check(status == 200 and body["available"] is True, f"hard heatmap: {body}")
    check(len(body["density"]) == 10, "density grid size")

    # --- validation errors ---
    status, body = _req("POST", "/api/fire", {"game_id": "nope", "row": 0, "col": 0})
    check(status == 404, f"unknown game should 404: {status}")
    assert_error_envelope(body, 404)

    status, body = _req("POST", "/api/fire", {"game_id": gid, "row": 99, "col": 0})
    check(status == 422, f"out-of-range coord should 422: {status} {body}")
    assert_error_envelope(body, 422)

    status, body = _req("POST", "/api/fire", {"game_id": gid, "row": -1, "col": 0})
    check(status == 422, f"negative coord should 422: {status} {body}")

    status, body = _req("POST", "/api/fire", {"game_id": gid, "row": 5.0, "col": 0})
    check(status == 422, f"float coord should 422: {status} {body}")

    # --- heatmap on easy -> available false ---
    status, body = _req("POST", "/api/new", {"difficulty": "easy"})
    easy_gid = body["game_id"]
    check(body["heatmap_available"] is False, "easy should not allow heatmap")
    status, body = _req("GET", f"/api/heatmap/{easy_gid}")
    check(status == 200 and body["available"] is False, f"easy heatmap: {body}")

    # --- game over -> 400 (play a full game to a win) ---
    status, over = _req("POST", "/api/new", {"difficulty": "easy"})
    og = over["game_id"]
    _req("POST", "/api/autoplace", {"game_id": og})
    _req("POST", "/api/confirm", {"game_id": og})
    winner = None
    for r in range(10):
        for c in range(10):
            s, b = _req("POST", "/api/fire", {"game_id": og, "row": r, "col": c})
            if s == 200 and b.get("winner"):
                winner = b["winner"]
                break
            if s == 400:   # already over
                break
        if winner:
            break
    check(winner is not None, "expected a winner after firing all cells")
    s, b = _req("POST", "/api/fire", {"game_id": og, "row": 0, "col": 1})
    check(s == 400, f"fire after over should 400: {s} {b}")

    # --- Salvo flow ---
    status, body = _req("POST", "/api/new", {"difficulty": "medium", "mode": "salvo"})
    sg = body["game_id"]
    check(body["mode"] == "salvo", "salvo mode")
    _req("POST", "/api/autoplace", {"game_id": sg})
    status, body = _req("POST", "/api/confirm", {"game_id": sg})
    n = body["player_salvo_size"]
    check(n == 5, f"start salvo size should be 5: {n}")
    # wrong count -> 400
    status, body = _req("POST", "/api/salvo",
                        {"game_id": sg, "cells": [{"row": 0, "col": 0}]})
    check(status == 400, f"wrong salvo count should 400: {status} {body}")
    # firing one shot through /api/fire on a Salvo game -> 400 (mode guard)
    status, body = _req("POST", "/api/fire", {"game_id": sg, "row": 7, "col": 7})
    check(status == 400, f"fire on salvo game should 400: {status} {body}")
    assert_error_envelope(body, 400)

    # oversized batch (more than SIZE cells) -> 422 at parse time, before the
    # exact-count check, so an unbounded body is never fully materialized.
    oversized = [{"row": r % 10, "col": c % 10}
                 for r in range(3) for c in range(5)]   # 15 > SIZE (10)
    status, body = _req("POST", "/api/salvo",
                        {"game_id": sg, "cells": oversized})
    check(status == 422, f"oversized salvo batch should 422: {status} {body}")
    assert_error_envelope(body, 422)

    # duplicate cells in the batch -> 400 (whole batch rejected, no mutation)
    dup = [{"row": 0, "col": 0}] * n
    status, body = _req("POST", "/api/salvo", {"game_id": sg, "cells": dup})
    check(status == 400, f"duplicate salvo cells should 400: {status} {body}")
    assert_error_envelope(body, 400)

    # correct count -> 200 with player_salvo / ai_salvo
    cells = [{"row": 0, "col": i} for i in range(n)]
    status, body = _req("POST", "/api/salvo", {"game_id": sg, "cells": cells})
    check(status == 200, f"salvo failed: {status} {body}")
    check("player_salvo" in body and "results" in body["player_salvo"],
          f"salvo response missing player_salvo: {body}")
    check(len(body["player_salvo"]["results"]) == n, "player salvo result count")
    check("ai_salvo" in body, "salvo response missing ai_salvo")

    # re-firing a previously-fired cell in the next batch -> 400
    n2 = body["player_salvo_size"]
    if body.get("winner") is None:
        reuse = [{"row": 0, "col": i} for i in range(n2)]
        status, body2 = _req("POST", "/api/salvo", {"game_id": sg, "cells": reuse})
        check(status == 400,
              f"already-fired salvo cell should 400: {status} {body2}")
        assert_error_envelope(body2, 400)

    # Salvo quota tracks ships-afloat end to end: fire valid full volleys and
    # assert that a side's volley size shrinks below the starting 5 as its
    # fleet loses ships (and the game stays completable). The AI side shrinks
    # reliably because the player's ordered full volleys sink the AI fleet; we
    # assert the AI salvo quota drops as its ships sink, proving the quota is
    # recomputed from live board truth over the wire (not just in the engine
    # unit test). Depending on a random "easy" AI to land enough hits to sink a
    # PLAYER ship first is non-deterministic, so the player-side shrink is left
    # to the deterministic engine unit test; here we check the reliable side.
    # Player targets come from the ENEMY board state (`ai_board`), where the
    # player's prior shots are recorded, so a volley never re-fires a cell.
    status, body = _req("POST", "/api/new", {"difficulty": "easy", "mode": "salvo"})
    sg2 = body["game_id"]
    _req("POST", "/api/autoplace", {"game_id": sg2})
    status, body = _req("POST", "/api/confirm", {"game_id": sg2})
    start_n = body["player_salvo_size"]
    start_ai_n = body["ai_salvo_size"]
    check(start_n == 5 and start_ai_n == 5,
          f"fresh salvo sizes should be 5: player={start_n} ai={start_ai_n}")

    def untried_enemy_cells(ai_board):
        return [(r, c) for r in range(10) for c in range(10)
                if ai_board[r][c] not in ("X", "o", "#")]

    ai_shrank_to = None
    cur = start_n
    ai_board = body["ai_board"]
    for _ in range(60):
        avail = untried_enemy_cells(ai_board)
        if len(avail) < cur:
            break   # not enough fresh enemy cells left to fire a full volley
        fcells = [{"row": r, "col": c} for (r, c) in avail[:cur]]
        s, b = _req("POST", "/api/salvo", {"game_id": sg2, "cells": fcells})
        check(s == 200, f"progress salvo failed: {s} {b}")
        ai_board = b["ai_board"]
        # Quota is always capped by remaining targets, so the game never stalls.
        check(b["player_salvo_size"] <= len(untried_enemy_cells(ai_board)) + cur,
              "player quota should stay completable")
        if b["ai_salvo_size"] < start_ai_n:
            ai_shrank_to = b["ai_salvo_size"]
            break
        if b.get("winner"):
            break
        cur = b["player_salvo_size"]
    check(ai_shrank_to is not None and ai_shrank_to < start_ai_n,
          f"AI salvo size should shrink below {start_ai_n} as its ships sink; "
          f"got {ai_shrank_to}")

    # --- cross-kind session IDs ---
    # a human ID on a spectator route -> 404 (not a 500)
    status, body = _req("POST", "/api/spectate/step", {"game_id": gid})
    check(status == 404, f"human ID on spectator route should 404: {status} {body}")
    assert_error_envelope(body, 404)

    # --- Spectator flow ---
    status, body = _req("POST", "/api/spectate/new",
                        {"diff_a": "easy", "diff_b": "hard"})
    check(status == 200 and body["spectator"] is True, f"spectate new: {body}")
    spg = body["game_id"]
    check(body["turn"] == "A" and body["winner"] is None, f"spectate init: {body}")

    # a spectator ID on human routes -> 404 (not a caught 500)
    for path in ("/api/fire", "/api/salvo"):
        payload = {"game_id": spg, "row": 0, "col": 0} if path == "/api/fire" \
            else {"game_id": spg, "cells": [{"row": 0, "col": 0}]}
        status, body = _req("POST", path, payload)
        check(status == 404, f"spectator ID on {path} should 404: {status} {body}")
        assert_error_envelope(body, 404)
    status, body = _req("GET", f"/api/heatmap/{spg}")
    check(status == 404, f"spectator ID on heatmap should 404: {status} {body}")
    assert_error_envelope(body, 404)
    winner_label = None
    for _ in range(500):
        status, body = _req("POST", "/api/spectate/step", {"game_id": spg})
        check(status == 200, f"spectate step failed: {status} {body}")
        for key in ("last_move", "last_side", "board_a", "board_b"):
            check(key in body, f"spectate step missing {key}")
        if body["winner"] is not None:
            winner_label = body["winner_label"]
            break
    check(winner_label in ("A wins", "B wins"), f"no spectator winner: {winner_label}")

    # --- static assets ---
    status, body = _req("GET", "/")
    check(status == 200 and "<html" in body.lower(), "index.html not served")
    for asset in ("game3d.js", "style.css", "sound.js"):
        status, _ = _req("GET", f"/static/{asset}")
        check(status == 200, f"/static/{asset} not served: {status}")

    print("ALL HTTP CHECKS PASSED")


if __name__ == "__main__":
    main()
