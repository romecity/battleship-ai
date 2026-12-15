"""
test_session.py — Unit tests for SessionStore eviction.

Covers the size cap (oldest entries dropped when over MAX_GAMES) and idle
expiry (entries older than MAX_IDLE_SECONDS dropped on evict()).
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.main import SessionStore


def test_size_cap_drops_oldest():
    store = SessionStore()
    store.MAX_GAMES = 3
    ids = []
    for i in range(6):
        gid = store.create(game=object(), tag=i)
        ids.append(gid)
        time.sleep(0.001)   # ensure strictly increasing last_seen
    # never exceeds the cap
    assert len(store) <= 3
    # the three oldest are gone, the three newest survive
    for gid in ids[:3]:
        assert gid not in store
    for gid in ids[3:]:
        assert gid in store


def test_idle_expiry():
    store = SessionStore()
    store.MAX_IDLE_SECONDS = 1
    gid = store.create(game=object())
    assert gid in store
    # backdate last_seen beyond the idle window
    store._items[gid]["last_seen"] = time.time() - 10
    store.evict()
    assert gid not in store


def test_fresh_game_survives_eviction():
    store = SessionStore()
    store.MAX_GAMES = 2
    old1 = store.create(game=object())
    old2 = store.create(game=object())
    fresh = store.create(game=object())   # triggers evict on create
    assert fresh in store
    assert old1 not in store


def test_idle_entry_not_revived_by_get():
    """get() must not refresh an already-expired entry; it drops it instead."""
    store = SessionStore()
    store.MAX_IDLE_SECONDS = 1
    gid = store.create(game=object())
    # backdate beyond the idle window, then access through get()
    store._items[gid]["last_seen"] = time.time() - 10
    assert store.get(gid) is None       # expired, not revived
    assert gid not in store             # and removed from the store


def test_ids_are_high_entropy_and_unique():
    """Session IDs are long unguessable tokens, not short handles."""
    store = SessionStore()
    ids = {store.create(game=object()) for _ in range(50)}
    assert len(ids) == 50               # no collisions
    assert all(len(i) >= 16 for i in ids)   # token_urlsafe(16) ~ 22 chars


def test_entry_has_per_session_lock():
    """Each entry carries its own lock so mutations can be serialized."""
    import threading
    store = SessionStore()
    gid = store.create(game=object())
    entry = store.get(gid)
    lock = entry["lock"]
    # a real lock: acquirable and releasable, and distinct per session
    assert lock.acquire(blocking=False) is True
    lock.release()
    gid2 = store.create(game=object())
    assert store.get(gid2)["lock"] is not lock
    assert isinstance(lock, type(threading.Lock()))
