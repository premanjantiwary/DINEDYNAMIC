import json
import os
import sqlite3
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DINEDYNAMIC_DB_PATH", os.path.join(BASE_DIR, "dinedynamic.db"))
LEGACY_JSON_PATH = os.path.join(BASE_DIR, "data_store.json")

_DB_LOCK = threading.RLock()
_INITIALIZED = False
_MEM_CACHE = None


def atomic_lock():
    """Return the re-entrant DB lock for atomic read-check-modify-write cycles."""
    return _DB_LOCK


def _get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db(initial_venues=None):
    global _INITIALIZED
    with _DB_LOCK:
        if _INITIALIZED and os.path.exists(DB_PATH):
            return
        conn = _get_conn()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS kv_store (
                    collection TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL DEFAULT (strftime('%s','now'))
                )
            """)
            cur = conn.execute("SELECT COUNT(*) FROM kv_store")
            count = cur.fetchone()[0]
            if count == 0:
                seed = None
                if os.path.exists(LEGACY_JSON_PATH):
                    try:
                        with open(LEGACY_JSON_PATH, "r", encoding="utf-8") as f:
                            seed = json.load(f)
                    except Exception:
                        seed = None
                if not isinstance(seed, dict):
                    seed = {
                        "venues": initial_venues or [],
                        "reservations": [],
                        "payments": [],
                        "users": [],
                        "sessions": {},
                        "splits": [],
                        "settings": {}
                    }
                for key in ("venues", "reservations", "payments", "users", "sessions", "splits", "settings"):
                    default_val = {} if key in ("sessions", "settings") else []
                    conn.execute(
                        "INSERT OR REPLACE INTO kv_store (collection, payload) VALUES (?, ?)",
                        (key, json.dumps(seed.get(key, default_val)))
                    )
                conn.commit()
            _INITIALIZED = True
        finally:
            conn.close()


def load_data(initial_venues=None):
    global _MEM_CACHE
    init_db(initial_venues=initial_venues)
    with _DB_LOCK:
        if _MEM_CACHE is not None:
            return json.loads(_MEM_CACHE)
        conn = _get_conn()
        try:
            rows = conn.execute("SELECT collection, payload FROM kv_store").fetchall()
            data = {
                "venues": [],
                "reservations": [],
                "payments": [],
                "users": [],
                "sessions": {},
                "splits": [],
                "settings": {}
            }
            for col, payload in rows:
                try:
                    data[col] = json.loads(payload)
                except Exception:
                    pass
            if not data.get("venues") and initial_venues:
                data["venues"] = initial_venues
            _MEM_CACHE = json.dumps(data)
            return json.loads(_MEM_CACHE)
        finally:
            conn.close()


def save_data(data):
    global _MEM_CACHE
    init_db()
    with _DB_LOCK:
        conn = _get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for key, val in data.items():
                conn.execute(
                    "INSERT OR REPLACE INTO kv_store (collection, payload, updated_at) VALUES (?, ?, strftime('%s','now'))",
                    (key, json.dumps(val))
                )
            conn.commit()
            _MEM_CACHE = json.dumps(data)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
