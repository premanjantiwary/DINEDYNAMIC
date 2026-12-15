import json
import os
import sqlite3
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DINEDYNAMIC_DB_PATH", os.path.join(BASE_DIR, "dinedynamic.db"))
LEGACY_JSON_PATH = os.path.join(BASE_DIR, "data_store.json")

_DB_LOCK = threading.RLock()
_INITIALIZED = False
_MEM_CACHE = None


def _get_database_url():
    return (os.environ.get("DATABASE_URL") or os.environ.get("SUPABASE_DB_URL") or "").strip()


def _get_pg_driver():
    for name in ("psycopg", "psycopg2"):
        try:
            return __import__(name)
        except ImportError:
            continue
    return None


def is_postgres_active():
    return bool(_get_database_url() and _get_pg_driver() is not None)


def atomic_lock():
    """Return the re-entrant DB lock for atomic read-check-modify-write cycles."""
    return _DB_LOCK


def _get_sqlite_conn():
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _get_pg_conn():
    driver = _get_pg_driver()
    url = _get_database_url()
    return driver.connect(url)


def _slot_key_from_reservation(r):
    vid = str(r.get("venueId") or "").strip()
    tid = str(r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}").strip()
    slot_ts = int(float(r.get("scheduledAt") or r.get("createdAt") or 0))
    # Bucket to 30-minute slot window for DB-level uniqueness
    bucket = slot_ts - (slot_ts % 1800) if slot_ts > 0 else 0
    return vid, tid, str(bucket)


def _sync_reservations_index_sqlite(conn, reservations):
    now = time.time()
    conn.execute("DELETE FROM reservations_index")
    for r in (reservations or []):
        rid = str(r.get("id") or "").strip()
        if not rid:
            continue
        vid, tid, slot_key = _slot_key_from_reservation(r)
        status = str(r.get("status") or "held").lower()
        expires_at = float(r.get("holdExpiresAt") or 0)
        sched_ts = float(r.get("scheduledAt") or r.get("createdAt") or 0)
        if status == "held" and expires_at > 0 and expires_at <= now:
            status = "expired"
        elif status in ("held", "confirmed") and (tid == "T-00" or slot_key == "0" or (sched_ts > 0 and sched_ts < now - 86400)):
            status = "archived"
        conn.execute(
            """
            INSERT INTO reservations_index (reservation_id, venue_id, table_id, slot_key, status, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (rid, vid, tid, slot_key, status, expires_at),
        )


def _sync_reservations_index_pg(cur, reservations):
    now = time.time()
    cur.execute("DELETE FROM reservations_index")
    for r in (reservations or []):
        rid = str(r.get("id") or "").strip()
        if not rid:
            continue
        vid, tid, slot_key = _slot_key_from_reservation(r)
        status = str(r.get("status") or "held").lower()
        expires_at = float(r.get("holdExpiresAt") or 0)
        sched_ts = float(r.get("scheduledAt") or r.get("createdAt") or 0)
        if status == "held" and expires_at > 0 and expires_at <= now:
            status = "expired"
        elif status in ("held", "confirmed") and (tid == "T-00" or slot_key == "0" or (sched_ts > 0 and sched_ts < now - 86400)):
            status = "archived"
        cur.execute(
            """
            INSERT INTO reservations_index (reservation_id, venue_id, table_id, slot_key, status, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (rid, vid, tid, slot_key, status, expires_at),
        )


def _sync_relational_tables_pg(cur, data):
    cur.execute("DELETE FROM venues")
    for v in (data.get("venues") or []):
        vid = str(v.get("id") or "").strip()
        if not vid:
            continue
        cur.execute(
            """
            INSERT INTO venues (id, name, hub_area, open_time, close_time, avg_spend_paise, verified_rating, is_approved, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, hub_area = EXCLUDED.hub_area, avg_spend_paise = EXCLUDED.avg_spend_paise, verified_rating = EXCLUDED.verified_rating, is_approved = EXCLUDED.is_approved, updated_at = EXCLUDED.updated_at
            """,
            (
                vid,
                str(v.get("name") or "Cafe"),
                str(v.get("hubArea") or "Dehradun"),
                str(v.get("openTime") or "09:00"),
                str(v.get("closeTime") or "23:00"),
                int(v.get("avgSpendPaise") or 0),
                float(v.get("verifiedRating") or 4.8),
                bool(v.get("isApproved", True) is not False),
                time.time(),
            ),
        )

    cur.execute("DELETE FROM users")
    for u in (data.get("users") or []):
        uid = str(u.get("id") or "").strip()
        if not uid:
            continue
        cur.execute(
            """
            INSERT INTO users (id, name, email, phone, role, linked_venue_id, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, email = EXCLUDED.email, phone = EXCLUDED.phone, role = EXCLUDED.role, linked_venue_id = EXCLUDED.linked_venue_id
            """,
            (
                uid,
                str(u.get("name") or "Guest"),
                str(u.get("email") or ""),
                str(u.get("phone") or ""),
                str(u.get("role") or "user"),
                u.get("linkedVenueId"),
                float(u.get("createdAt") or time.time()),
            ),
        )

    cur.execute("DELETE FROM payments")
    for p in (data.get("payments") or []):
        pid = str(p.get("id") or p.get("txnId") or "").strip()
        if not pid:
            continue
        cur.execute(
            """
            INSERT INTO payments (id, venue_id, reservation_id, hold_id, total_paid_paise, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, total_paid_paise = EXCLUDED.total_paid_paise
            """,
            (
                pid,
                str(p.get("venueId") or ""),
                str(p.get("reservationId") or ""),
                str(p.get("holdId") or ""),
                int(p.get("totalPaidPaise") or p.get("payablePaise") or 0),
                str(p.get("status") or "pending"),
                float(p.get("createdAt") or time.time()),
            ),
        )

    cur.execute("DELETE FROM celebrations")
    for c in (data.get("celebrations") or []):
        cid = str(c.get("id") or "").strip()
        if not cid:
            continue
        cur.execute(
            """
            INSERT INTO celebrations (id, venue_id, occasion, booking_type, event_date, start_time, guest_count, status, total_paise, paid_paise, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, paid_paise = EXCLUDED.paid_paise
            """,
            (
                cid,
                str(c.get("venueId") or ""),
                str(c.get("occasion") or ""),
                str(c.get("bookingType") or "special_table"),
                str(c.get("eventDate") or ""),
                str(c.get("startTime") or ""),
                int(c.get("guestCount") or 2),
                str(c.get("status") or "request_submitted"),
                int(c.get("totalPaise") or 0),
                int(c.get("paidPaise") or 0),
                float(c.get("createdAt") or time.time()),
            ),
        )

    cur.execute("DELETE FROM groups")
    for g in (data.get("groups") or []):
        gid = str(g.get("id") or "").strip()
        if not gid:
            continue
        cur.execute(
            """
            INSERT INTO groups (id, name, owner_id, event_date, start_time, budget_paise, winning_venue_id, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, winning_venue_id = EXCLUDED.winning_venue_id
            """,
            (
                gid,
                str(g.get("name") or ""),
                str(g.get("ownerId") or ""),
                str(g.get("date") or g.get("eventDate") or ""),
                str(g.get("time") or g.get("startTime") or ""),
                int(g.get("budgetPaise") or 0),
                g.get("winningVenueId"),
                str(g.get("status") or "open"),
                float(g.get("createdAt") or time.time()),
            ),
        )


def init_db(initial_venues=None):
    global _INITIALIZED
    with _DB_LOCK:
        if is_postgres_active():
            if _INITIALIZED:
                return
            conn = _get_pg_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("""
                        CREATE TABLE IF NOT EXISTS kv_store (
                            collection TEXT PRIMARY KEY,
                            payload TEXT NOT NULL,
                            updated_at DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW())
                        )
                    """)
                    cur.execute("""
                        CREATE TABLE IF NOT EXISTS reservations_index (
                            reservation_id TEXT PRIMARY KEY,
                            venue_id TEXT NOT NULL,
                            table_id TEXT NOT NULL,
                            slot_key TEXT NOT NULL,
                            status TEXT NOT NULL,
                            expires_at DOUBLE PRECISION NOT NULL DEFAULT 0
                        )
                    """)
                    cur.execute("DROP INDEX IF EXISTS uniq_active_table_slot")
                    cur.execute("""
                        CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_table_slot_v2
                        ON reservations_index (venue_id, table_id, slot_key)
                        WHERE status IN ('held', 'confirmed')
                    """)
                    cur.execute("SELECT COUNT(*) FROM kv_store")
                    count = cur.fetchone()[0]
                    if count == 0:
                        seed = _build_seed_data(initial_venues)
                        for key in ("venues", "reservations", "payments", "users", "sessions", "splits", "settings"):
                            default_val = {} if key in ("sessions", "settings") else []
                            cur.execute(
                                """
                                INSERT INTO kv_store (collection, payload)
                                VALUES (%s, %s)
                                ON CONFLICT (collection) DO UPDATE SET payload = EXCLUDED.payload
                                """,
                                (key, json.dumps(seed.get(key, default_val))),
                            )
                        _sync_reservations_index_pg(cur, seed.get("reservations", []))
                conn.commit()
                _INITIALIZED = True
            finally:
                conn.close()
            return

        if _INITIALIZED and os.path.exists(DB_PATH):
            return
        conn = _get_sqlite_conn()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS kv_store (
                    collection TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL DEFAULT (strftime('%s','now'))
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS reservations_index (
                    reservation_id TEXT PRIMARY KEY,
                    venue_id TEXT NOT NULL,
                    table_id TEXT NOT NULL,
                    slot_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    expires_at REAL NOT NULL DEFAULT 0
                )
            """)
            conn.execute("DROP INDEX IF EXISTS uniq_active_table_slot")
            conn.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_table_slot_v2
                ON reservations_index (venue_id, table_id, slot_key)
                WHERE status IN ('held', 'confirmed')
            """)
            cur = conn.execute("SELECT COUNT(*) FROM kv_store")
            count = cur.fetchone()[0]
            if count == 0:
                seed = _build_seed_data(initial_venues)
                for key in ("venues", "reservations", "payments", "users", "sessions", "splits", "settings"):
                    default_val = {} if key in ("sessions", "settings") else []
                    conn.execute(
                        "INSERT OR REPLACE INTO kv_store (collection, payload) VALUES (?, ?)",
                        (key, json.dumps(seed.get(key, default_val))),
                    )
                _sync_reservations_index_sqlite(conn, seed.get("reservations", []))
            conn.commit()
            _INITIALIZED = True
        finally:
            conn.close()


def _build_seed_data(initial_venues):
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
            "settings": {},
        }
    return seed


def load_data(initial_venues=None):
    global _MEM_CACHE
    init_db(initial_venues=initial_venues)
    with _DB_LOCK:
        if _MEM_CACHE is not None:
            return json.loads(_MEM_CACHE)
        if is_postgres_active():
            conn = _get_pg_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT collection, payload FROM kv_store")
                    rows = cur.fetchall()
            finally:
                conn.close()
        else:
            conn = _get_sqlite_conn()
            try:
                rows = conn.execute("SELECT collection, payload FROM kv_store").fetchall()
            finally:
                conn.close()

        data = {
            "venues": [],
            "reservations": [],
            "payments": [],
            "users": [],
            "sessions": {},
            "splits": [],
            "settings": {},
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


def save_data(data):
    global _MEM_CACHE
    init_db()
    with _DB_LOCK:
        if is_postgres_active():
            conn = _get_pg_conn()
            try:
                with conn.cursor() as cur:
                    for key, val in data.items():
                        cur.execute(
                            """
                            INSERT INTO kv_store (collection, payload, updated_at)
                            VALUES (%s, %s, EXTRACT(EPOCH FROM NOW()))
                            ON CONFLICT (collection)
                            DO UPDATE SET payload = EXCLUDED.payload, updated_at = EXCLUDED.updated_at
                            """,
                            (key, json.dumps(val)),
                        )
                    if "reservations" in data:
                        _sync_reservations_index_pg(cur, data.get("reservations", []))
                    _sync_relational_tables_pg(cur, data)
                conn.commit()
                _MEM_CACHE = json.dumps(data)
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            return

        conn = _get_sqlite_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for key, val in data.items():
                conn.execute(
                    "INSERT OR REPLACE INTO kv_store (collection, payload, updated_at) VALUES (?, ?, strftime('%s','now'))",
                    (key, json.dumps(val)),
                )
            if "reservations" in data:
                _sync_reservations_index_sqlite(conn, data.get("reservations", []))
            conn.commit()
            _MEM_CACHE = json.dumps(data)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def get_db_status():
    init_db()
    backend = "postgres" if is_postgres_active() else "sqlite"
    active_count = 0
    if is_postgres_active():
        conn = _get_pg_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM reservations_index WHERE status IN ('held','confirmed')")
                active_count = cur.fetchone()[0]
        finally:
            conn.close()
    else:
        conn = _get_sqlite_conn()
        try:
            active_count = conn.execute(
                "SELECT COUNT(*) FROM reservations_index WHERE status IN ('held','confirmed')"
            ).fetchone()[0]
        finally:
            conn.close()
    return {
        "backend": backend,
        "connected": True,
        "uniqueSlotIndex": True,
        "activeReservationsIndexed": active_count,
        "checkedAt": time.time(),
    }
