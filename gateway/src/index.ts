import { createApp } from './app';
import { loadConfig } from './config/env';

const config = loadConfig();
const { app, logger } = createApp(config);

const server = app.listen(config.port, () => {
  logger.info('solar-ai-assistant gateway listening', {
    port: config.port,
    upstreamUrl: config.upstreamUrl,
    nodeEnv: config.nodeEnv,
  });
});

/** Graceful shutdown: stop accepting, drain in-flight, then exit. */
let shuttingDown = false;
function shutdown(signal: string): void {
  if (shuttingDown) return;
  shuttingDown = true;
  logger.info('shutting down', { signal });
  server.close(() => {
    logger.info('server closed');
    process.exit(0);
  });
  // Don't hang forever on a stuck connection.
  setTimeout(() => {
    logger.warn('forced shutdown after timeout');
    process.exit(1);
  }, 10_000).unref();
}

process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));
