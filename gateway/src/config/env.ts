/**
 * Centralised, validated configuration.
 *
 * All environment access lives here. The rest of the codebase receives an
 * `AppConfig` object, which makes tests able to construct configs directly
 * instead of mutating `process.env`.
 */
export interface AppConfig {
  nodeEnv: 'development' | 'test' | 'production';
  port: number;
  jwtSecret: string;
  jwtExpiresIn: string;
  demoUserEmail: string;
  demoUserPasswordHash: string;
  upstreamUrl: string;
  upstreamApiKey: string | undefined;
  upstreamTimeoutMs: number;
  rateLimitCapacity: number;
  rateLimitRefillPerSecond: number;
  corsOrigins: string[];
  metricsToken: string | undefined;
  logLevel: 'debug' | 'info' | 'warn' | 'error' | 'silent';
}

const DEV_JWT_SECRET = 'dev-only-insecure-secret-do-not-use-in-production';
const DEV_DEMO_HASH =
  'scrypt:7d8d7d395d3af51ed5810e9f472604b7:fa9a34fe435e328a4a4dc05f885cbeabefdca86353bc257f22b21910af334c09a861a6362c0b56d37ce348e1e6a81866290be577e3bfea063e7bdbd181ac46bf';

function parsePositiveInt(raw: string | undefined, fallback: number, name: string): number {
  if (raw === undefined || raw === '') return fallback;
  const value = Number(raw);
  if (!Number.isInteger(value) || value <= 0) {
    throw new Error(`Invalid ${name}: expected a positive integer, got "${raw}"`);
  }
  return value;
}

function parsePositiveNumber(raw: string | undefined, fallback: number, name: string): number {
  if (raw === undefined || raw === '') return fallback;
  const value = Number(raw);
  if (!Number.isFinite(value) || value <= 0) {
    throw new Error(`Invalid ${name}: expected a positive number, got "${raw}"`);
  }
  return value;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): AppConfig {
  const nodeEnvRaw = env.NODE_ENV ?? 'development';
  if (nodeEnvRaw !== 'development' && nodeEnvRaw !== 'test' && nodeEnvRaw !== 'production') {
    throw new Error(`Invalid NODE_ENV: "${nodeEnvRaw}"`);
  }
  const nodeEnv = nodeEnvRaw;
  const isProd = nodeEnv === 'production';

  const jwtSecret = env.JWT_SECRET ?? (isProd ? '' : DEV_JWT_SECRET);
  if (isProd && jwtSecret.length < 32) {
    throw new Error('JWT_SECRET must be set to at least 32 characters in production');
  }
  if (!isProd && env.JWT_SECRET === undefined) {
    // Loud, but non-fatal outside production so a fresh clone runs.
    console.warn('[config] JWT_SECRET not set — using an insecure dev-only secret');
  }

  const demoUserPasswordHash = env.DEMO_USER_PASSWORD_HASH ?? (isProd ? '' : DEV_DEMO_HASH);
  if (isProd && !demoUserPasswordHash.startsWith('scrypt:')) {
    throw new Error('DEMO_USER_PASSWORD_HASH must be a scrypt hash in production (see .env.example)');
  }

  // Solar AI Assistant Python (FastAPI) service. Locally http://localhost:8000;
  // under docker-compose the service name resolves: http://api:8000
  const upstreamUrl = (env.UPSTREAM_URL ?? 'http://localhost:8000').replace(/\/+$/, '');
  // Validate eagerly so a typo fails at boot, not on the first request.
  new URL(upstreamUrl);

  const logLevelRaw = env.LOG_LEVEL ?? (nodeEnv === 'test' ? 'silent' : 'info');
  if (!['debug', 'info', 'warn', 'error', 'silent'].includes(logLevelRaw)) {
    throw new Error(`Invalid LOG_LEVEL: "${logLevelRaw}"`);
  }

  return {
    nodeEnv,
    port: parsePositiveInt(env.PORT, 3000, 'PORT'),
    jwtSecret,
    jwtExpiresIn: env.JWT_EXPIRES_IN ?? '1h',
    demoUserEmail: (env.DEMO_USER_EMAIL ?? 'demo@example.com').toLowerCase(),
    demoUserPasswordHash,
    upstreamUrl,
    upstreamApiKey: env.UPSTREAM_API_KEY ? env.UPSTREAM_API_KEY : undefined,
    upstreamTimeoutMs: parsePositiveInt(env.UPSTREAM_TIMEOUT_MS, 30_000, 'UPSTREAM_TIMEOUT_MS'),
    rateLimitCapacity: parsePositiveInt(env.RATE_LIMIT_CAPACITY, 20, 'RATE_LIMIT_CAPACITY'),
    rateLimitRefillPerSecond: parsePositiveNumber(
      env.RATE_LIMIT_REFILL_PER_SECOND,
      1,
      'RATE_LIMIT_REFILL_PER_SECOND',
    ),
    corsOrigins: (env.CORS_ORIGINS ?? '')
      .split(',')
      .map((origin) => origin.trim())
      .filter(Boolean),
    metricsToken: env.METRICS_TOKEN ? env.METRICS_TOKEN : undefined,
    logLevel: logLevelRaw as AppConfig['logLevel'],
  };
}
