import { Router } from 'express';
import type { AppConfig } from '../config/env';
import { ApiError } from '../services/errors';
import type { Metrics } from '../services/metrics';

/**
 * GET /health  — liveness: the gateway process is up. Deliberately does
 *                not call the upstream, so an upstream outage does not
 *                make orchestrators kill a healthy gateway.
 * GET /ready   — readiness + upstream reachability (best-effort, short
 *                timeout). 503 when the upstream cannot be reached.
 * GET /metrics — JSON metrics snapshot; optionally token-protected.
 */
export function healthRouter(config: AppConfig, metrics: Metrics): Router {
  const router = Router();

  router.get('/health', (_req, res) => {
    res.json({
      status: 'ok',
      service: 'solar-ai-assistant-gateway',
      uptimeSeconds: metrics.snapshot().uptimeSeconds,
      timestamp: new Date().toISOString(),
    });
  });

  router.get('/ready', async (req, res) => {
    let upstream: 'ok' | 'unreachable' = 'unreachable';
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 2000);
      try {
        // Any HTTP response (even 404) proves the service is listening.
        await fetch(`${config.upstreamUrl}/health`, {
          signal: controller.signal,
          headers: { 'x-request-id': req.requestId },
        });
        upstream = 'ok';
      } finally {
        clearTimeout(timer);
      }
    } catch {
      upstream = 'unreachable';
    }
    res.status(upstream === 'ok' ? 200 : 503).json({
      status: upstream === 'ok' ? 'ready' : 'not_ready',
      gateway: 'ok',
      upstream,
      upstreamUrl: config.upstreamUrl,
    });
  });

  router.get('/metrics', (req, res, next) => {
    if (config.metricsToken !== undefined && req.header('x-metrics-token') !== config.metricsToken) {
      next(new ApiError(401, 'unauthorized', 'Missing or invalid x-metrics-token header'));
      return;
    }
    res.json(metrics.snapshot());
  });

  return router;
}
