import cors from 'cors';
import express, { type Express } from 'express';
import helmet from 'helmet';
import type { AppConfig } from './config/env';
import { authMiddleware } from './middleware/auth';
import { errorHandlerMiddleware, notFoundMiddleware } from './middleware/errorHandler';
import { rateLimitMiddleware } from './middleware/rateLimit';
import { requestIdMiddleware } from './middleware/requestId';
import { requestLoggerMiddleware } from './middleware/requestLogger';
import { authRouter } from './routes/auth';
import { healthRouter } from './routes/health';
import { proxyRouter } from './routes/proxy';
import { statusRouter } from './routes/status';
import { createLogger, type Logger } from './services/logger';
import { Metrics } from './services/metrics';
import { TokenBucketRateLimiter } from './services/rateLimiter';
import { UpstreamClient } from './services/upstream';
import './types';

export interface GatewayApp {
  app: Express;
  metrics: Metrics;
  logger: Logger;
}

/**
 * Builds the Express app without binding a port, so tests can drive it
 * with supertest and `index.ts` owns the server lifecycle.
 *
 * Middleware order is deliberate:
 *   request-id → security headers → CORS → JSON parsing → logging/metrics
 *   → public routes (status, health, login) → auth → rate limit → proxy
 * Auth runs before rate limiting on /api/* so the limiter can key on the
 * authenticated user; login gets its own IP-keyed limiter to slow down
 * credential stuffing.
 */
export function createApp(config: AppConfig): GatewayApp {
  const logger = createLogger(config.logLevel);
  const metrics = new Metrics();
  const upstream = new UpstreamClient(config, metrics, logger);
  const apiLimiter = new TokenBucketRateLimiter(config.rateLimitCapacity, config.rateLimitRefillPerSecond);
  const loginLimiter = new TokenBucketRateLimiter(
    Math.min(config.rateLimitCapacity, 10),
    Math.min(config.rateLimitRefillPerSecond, 0.5),
  );

  const app = express();
  app.disable('x-powered-by');
  // Behind Render/compose proxies the client IP arrives via X-Forwarded-For.
  app.set('trust proxy', 1);

  app.use(requestIdMiddleware);
  app.use(helmet({ contentSecurityPolicy: false })); // status page uses inline script/style
  app.use(
    cors({
      origin: config.corsOrigins.length > 0 ? config.corsOrigins : false,
      methods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
    }),
  );
  // 5 MB: enough for a base64-encoded solar request payload, small enough to
  // reject abuse before it reaches the Python service.
  app.use(express.json({ limit: '5mb' }));
  app.use(requestLoggerMiddleware(logger, metrics));

  app.use(statusRouter());
  app.use(healthRouter(config, metrics));
  app.use('/auth', rateLimitMiddleware(loginLimiter, metrics), authRouter(config));

  app.use('/api', authMiddleware(config.jwtSecret), rateLimitMiddleware(apiLimiter, metrics), proxyRouter(upstream));

  app.use(notFoundMiddleware);
  app.use(errorHandlerMiddleware(logger));

  return { app, metrics, logger };
}
