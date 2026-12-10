/**
 * Minimal structured JSON logger.
 *
 * One JSON object per line on stdout — the format log aggregators
 * (Render, CloudWatch, Loki, Datadog) ingest without a parser config.
 * Deliberately dependency-free; swapping in pino later only touches
 * this file because callers use the `Logger` interface.
 */
export type LogLevel = 'debug' | 'info' | 'warn' | 'error' | 'silent';

const LEVEL_ORDER: Record<Exclude<LogLevel, 'silent'>, number> = {
  debug: 10,
  info: 20,
  warn: 30,
  error: 40,
};

export interface Logger {
  debug(msg: string, fields?: Record<string, unknown>): void;
  info(msg: string, fields?: Record<string, unknown>): void;
  warn(msg: string, fields?: Record<string, unknown>): void;
  error(msg: string, fields?: Record<string, unknown>): void;
  child(bindings: Record<string, unknown>): Logger;
}

export function createLogger(
  level: LogLevel = 'info',
  bindings: Record<string, unknown> = {},
  write: (line: string) => void = (line) => process.stdout.write(`${line}\n`),
): Logger {
  const threshold = level === 'silent' ? Number.POSITIVE_INFINITY : LEVEL_ORDER[level];

  const emit = (lvl: Exclude<LogLevel, 'silent'>, msg: string, fields?: Record<string, unknown>): void => {
    if (LEVEL_ORDER[lvl] < threshold) return;
    write(
      JSON.stringify({
        ts: new Date().toISOString(),
        level: lvl,
        msg,
        ...bindings,
        ...fields,
      }),
    );
  };

  return {
    debug: (msg, fields) => emit('debug', msg, fields),
    info: (msg, fields) => emit('info', msg, fields),
    warn: (msg, fields) => emit('warn', msg, fields),
    error: (msg, fields) => emit('error', msg, fields),
    child: (extra) => createLogger(level, { ...bindings, ...extra }, write),
  };
}
