// ============================================================================
// DINEDYNAMIC: CONCURRENCY-SAFE RESERVATION ENGINE
// Fast-Path: Redis SET NX PX + Atomic Lua Release
// Source of Truth: PostgreSQL Range Exclusion Lock (ACID)
// ============================================================================

import { ReservationHoldRequest, ReservationHoldResult } from '../types';

export interface RedisClientInterface {
  set(key: string, value: string, mode: string, durationMs: number, flag: string): Promise<'OK' | null>;
  eval(script: string, numKeys: number, key: string, arg: string): Promise<number>;
  del(key: string): Promise<number>;
}

export interface PostgresClientInterface {
  query(sql: string, params: any[]): Promise<{ rows: any[]; rowCount: number }>;
}

export class ReservationEngine {
  private static readonly HOLD_TTL_MS = 600000; // 10 minutes in milliseconds

  // Atomic Lua script: Releases lock ONLY if the token matches the owner
  private static readonly LUA_RELEASE_SCRIPT = `
    if redis.call("get", KEYS[1]) == ARGV[1] then
      return redis.call("del", KEYS[1])
    else
      return 0
    end
  `;

  /**
   * Phase 1: Fast-Path In-Memory Hold
   * Attempts to acquire an atomic lock in Redis before hitting the database.
   */
  public static async acquireHold(
    redis: RedisClientInterface,
    pg: PostgresClientInterface,
    req: ReservationHoldRequest
  ): Promise<ReservationHoldResult> {
    const slotTimestamp = req.startTime.toISOString();
    const redisLockKey = `hold:${req.tableId}:${slotTimestamp}`;
    const holdToken = req.idempotencyKey; // Unique token per hold attempt

    // 1. Redis Atomic SET NX PX
    // 'NX': Set only if not exists
    // 'PX': Millisecond expiration
    const acquired = await redis.set(
      redisLockKey,
      holdToken,
      'PX',
      this.HOLD_TTL_MS,
      'NX'
    );

    if (acquired !== 'OK') {
      return {
        success: false,
        error: 'SLOT_ALREADY_HELD: Another customer is currently holding this table slot.'
      };
    }

    const expiresAt = new Date(Date.now() + this.HOLD_TTL_MS);
    const checkInOtp = Math.floor(100000 + Math.random() * 900000).toString(); // 6-digit OTP

    // 2. PostgreSQL ACID Reservation Creation
    // Backed by no_overlapping_table_bookings exclusion constraint
    try {
      const sql = `
        INSERT INTO reservations (
          venue_id, table_id, guest_name, guest_phone, guest_email,
          party_size, booking_window, status, hold_token, hold_expires_at,
          check_in_otp, idempotency_key
        )
        VALUES (
          $1, $2, $3, $4, $5,
          $6, tstzrange($7, $8, '[)'), 'held', $9, $10,
          $11, $12
        )
        RETURNING id;
      `;

      const params = [
        req.venueId,
        req.tableId,
        req.guestName,
        req.guestPhone,
        req.guestEmail,
        req.partySize,
        req.startTime.toISOString(),
        req.endTime.toISOString(),
        holdToken,
        expiresAt.toISOString(),
        checkInOtp,
        req.idempotencyKey
      ];

      const result = await pg.query(sql, params);
      const reservationId = result.rows[0].id;

      return {
        success: true,
        holdId: holdToken,
        reservationId,
        expiresAt,
        checkInOtp
      };
    } catch (dbErr: any) {
      // If Postgres exclusion constraint trips, rollback Redis lock immediately!
      await this.releaseRedisLock(redis, req.tableId, slotTimestamp, holdToken);

      if (dbErr.code === '23P01') { // PostgreSQL exclusion_violation
        return {
          success: false,
          error: 'SLOT_CONFIRMED_UNAVAILABLE: Table already booked in database.'
        };
      }

      return {
        success: false,
        error: `DATABASE_ERROR: ${dbErr.message}`
      };
    }
  }

  /**
   * Phase 2: Atomic Lua Release
   */
  public static async releaseRedisLock(
    redis: RedisClientInterface,
    tableId: string,
    slotTimestamp: string,
    holdToken: string
  ): Promise<boolean> {
    const redisLockKey = `hold:${tableId}:${slotTimestamp}`;
    const result = await redis.eval(this.LUA_RELEASE_SCRIPT, 1, redisLockKey, holdToken);
    return result === 1;
  }

  /**
   * Phase 3: Finalize Confirmation upon User OTP / Check-in
   */
  public static async confirmReservation(
    pg: PostgresClientInterface,
    reservationId: string,
    holdToken: string
  ): Promise<boolean> {
    const sql = `
      UPDATE reservations
      SET status = 'confirmed', updated_at = clock_timestamp()
      WHERE id = $1 AND hold_token = $2 AND status = 'held' AND hold_expires_at > clock_timestamp()
      RETURNING id;
    `;
    const res = await pg.query(sql, [reservationId, holdToken]);
    return res.rowCount > 0;
  }
}
