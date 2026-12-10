import type { NextFunction, Request, Response } from 'express';
import { ApiError } from '../services/errors';
import type { Metrics } from '../services/metrics';
import type { TokenBucketRateLimiter } from '../services/rateLimiter';

/**
 * Per-client rate limiting. The client key is the authenticated user id
 * when available (so users behind one NAT don't share a bucket), falling
 * back to the IP address for unauthenticated routes such as login.
 */
export function rateLimitMiddleware(limiter: TokenBucketRateLimiter, metrics: Metrics) {
  return (req: Request, res: Response, next: NextFunction): void => {
    const key = req.user?.sub ?? req.ip ?? 'unknown';
    const decision = limiter.consume(key);

    res.setHeader('x-ratelimit-limit', String(decision.capacity));
    res.setHeader('x-ratelimit-remaining', String(decision.remaining));

    if (!decision.allowed) {
      metrics.recordRateLimitRejection();
      res.setHeader('retry-after', String(decision.retryAfterSeconds));
      next(
        new ApiError(429, 'rate_limited', 'Too many requests — slow down and retry later', {
          retryAfterSeconds: decision.retryAfterSeconds,
        }),
      );
      return;
    }
    next();
  };
}
