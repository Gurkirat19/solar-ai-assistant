/**
 * Per-client token-bucket rate limiter, implemented from scratch.
 *
 * Why a token bucket instead of a fixed window: it allows short bursts
 * (up to `capacity`) while enforcing a sustained rate
 * (`refillPerSecond`), and it has no window-boundary double-burst problem.
 *
 * Limitation (documented in the README): state is in-memory, so limits are
 * per-instance. A multi-instance deployment needs a shared store
 * (e.g. Redis with a Lua script for atomic refill+consume).
 */
export interface RateLimitDecision {
  allowed: boolean;
  /** Tokens left after this decision (floored, for headers). */
  remaining: number;
  capacity: number;
  /** Seconds until at least one token is available (0 when allowed). */
  retryAfterSeconds: number;
}

interface Bucket {
  tokens: number;
  lastRefillMs: number;
}

export class TokenBucketRateLimiter {
  private readonly buckets = new Map<string, Bucket>();
  private readonly capacity: number;
  private readonly refillPerSecond: number;
  private readonly now: () => number;
  /** Sweep idle buckets occasionally so the map cannot grow unbounded. */
  private lastSweepMs: number;

  constructor(capacity: number, refillPerSecond: number, now: () => number = Date.now) {
    if (capacity <= 0 || refillPerSecond <= 0) {
      throw new Error('Rate limiter capacity and refill rate must be positive');
    }
    this.capacity = capacity;
    this.refillPerSecond = refillPerSecond;
    this.now = now;
    this.lastSweepMs = now();
  }

  consume(key: string, cost = 1): RateLimitDecision {
    const nowMs = this.now();
    this.maybeSweep(nowMs);

    let bucket = this.buckets.get(key);
    if (bucket === undefined) {
      bucket = { tokens: this.capacity, lastRefillMs: nowMs };
      this.buckets.set(key, bucket);
    }

    const elapsedSeconds = Math.max(0, (nowMs - bucket.lastRefillMs) / 1000);
    bucket.tokens = Math.min(this.capacity, bucket.tokens + elapsedSeconds * this.refillPerSecond);
    bucket.lastRefillMs = nowMs;

    if (bucket.tokens >= cost) {
      bucket.tokens -= cost;
      return {
        allowed: true,
        remaining: Math.floor(bucket.tokens),
        capacity: this.capacity,
        retryAfterSeconds: 0,
      };
    }

    const deficit = cost - bucket.tokens;
    return {
      allowed: false,
      remaining: Math.floor(bucket.tokens),
      capacity: this.capacity,
      retryAfterSeconds: Math.max(1, Math.ceil(deficit / this.refillPerSecond)),
    };
  }

  /** Number of tracked clients — useful in tests and diagnostics. */
  get size(): number {
    return this.buckets.size;
  }

  private maybeSweep(nowMs: number): void {
    if (nowMs - this.lastSweepMs < 60_000) return;
    this.lastSweepMs = nowMs;
    // A bucket idle long enough to refill completely is equivalent to a
    // fresh bucket, so it can be dropped without changing behaviour.
    const fullRefillMs = (this.capacity / this.refillPerSecond) * 1000;
    for (const [key, bucket] of this.buckets) {
      if (nowMs - bucket.lastRefillMs > fullRefillMs) this.buckets.delete(key);
    }
  }
}
