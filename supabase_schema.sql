-- DineDynamic Supabase (PostgreSQL) Production Schema
-- Run this in Supabase SQL Editor when switching from local SQLite to Supabase Postgres.

CREATE TABLE IF NOT EXISTS kv_store (
    collection TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW())
);

CREATE TABLE IF NOT EXISTS reservations_index (
    reservation_id TEXT PRIMARY KEY,
    venue_id TEXT NOT NULL,
    table_id TEXT NOT NULL,
    slot_key TEXT NOT NULL,
    status TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL DEFAULT 0
);

-- Prevents double-booking or simultaneous active holds on the exact same table & 30-min slot
DROP INDEX IF EXISTS uniq_active_table_slot;
CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_table_slot_v2
ON reservations_index (venue_id, table_id, slot_key)
WHERE status IN ('held', 'confirmed');

CREATE INDEX IF NOT EXISTS idx_reservations_venue_status
ON reservations_index (venue_id, status);
