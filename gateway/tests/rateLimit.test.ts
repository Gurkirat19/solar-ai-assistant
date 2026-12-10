import request from 'supertest';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { createApp } from '../src/app';
import { TokenBucketRateLimiter } from '../src/services/rateLimiter';
import { authHeader, makeConfig, startMockUpstream, type MockUpstream } from './helpers';

describe('rate limiting', () => {
  let upstream: MockUpstream;
  beforeAll(async () => {
    upstream = await startMockUpstream();
  });
  afterAll(async () => {
    await upstream.close();
  });

  it('allows the burst capacity then returns 429 with Retry-After', async () => {
    const config = makeConfig({
      upstreamUrl: upstream.url,
      rateLimitCapacity: 3,
      rateLimitRefillPerSecond: 0.01,
    });
    const { app } = createApp(config);
    const headers = authHeader(config);

    for (let i = 0; i < 3; i += 1) {
      const res = await request(app).get('/api/inspections').set(headers);
      expect(res.status).toBe(200);
      expect(res.headers['x-ratelimit-limit']).toBe('3');
    }
    const limited = await request(app).get('/api/inspections').set(headers);
    expect(limited.status).toBe(429);
    expect(limited.body.error.code).toBe('rate_limited');
    expect(Number(limited.headers['retry-after'])).toBeGreaterThan(0);
    expect(limited.headers['x-ratelimit-remaining']).toBe('0');
  });
});

describe('TokenBucketRateLimiter (unit)', () => {
  it('refills over time and caps at capacity', () => {
    let now = 1_000_000;
    const limiter = new TokenBucketRateLimiter(2, 1, () => now); // 1 token/sec
    expect(limiter.consume('a').allowed).toBe(true);
    expect(limiter.consume('a').allowed).toBe(true);
    expect(limiter.consume('a').allowed).toBe(false);
    now += 1000; // +1 token
    expect(limiter.consume('a').allowed).toBe(true);
    now += 60_000; // would refill 60, capped at 2
    expect(limiter.consume('a').remaining).toBe(1);
  });

  it('tracks clients independently', () => {
    const limiter = new TokenBucketRateLimiter(1, 0.001);
    expect(limiter.consume('a').allowed).toBe(true);
    expect(limiter.consume('a').allowed).toBe(false);
    expect(limiter.consume('b').allowed).toBe(true);
  });
});
