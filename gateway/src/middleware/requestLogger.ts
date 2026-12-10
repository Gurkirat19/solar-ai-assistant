import type { NextFunction, Request, Response } from 'express';
import type { Logger } from '../services/logger';
import type { Metrics } from '../services/metrics';

/** Logs one structured line per request and records latency/count metrics. */
export function requestLoggerMiddleware(logger: Logger, metrics: Metrics) {
  return (req: Request, res: Response, next: NextFunction): void => {
    const started = process.hrtime.bigint();
    res.on('finish', () => {
      const latencyMs = Number(process.hrtime.bigint() - started) / 1e6;
      // Route pattern (e.g. /api/ai/chat) rather than the raw URL, so
      // metric cardinality stays bounded.
      const rawRoute = req.route?.path ? `${req.baseUrl}${String(req.route.path)}` : 'unmatched';
      const route = rawRoute === '*' || rawRoute === '/api*' ? '/api/*' : rawRoute;
      metrics.recordRequest(`${req.method} ${route}`, res.statusCode, latencyMs);
      logger.info('request completed', {
        requestId: req.requestId,
        method: req.method,
        path: req.originalUrl,
        route,
        status: res.statusCode,
        latencyMs: Math.round(latencyMs * 100) / 100,
        user: req.user?.sub,
      });
    });
    next();
  };
}
