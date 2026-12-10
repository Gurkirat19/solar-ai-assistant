/**
 * In-process metrics: request counts by route/status, a fixed-bucket
 * latency histogram, and counters for rate-limit rejections and upstream
 * failures. Exposed as JSON at GET /metrics.
 *
 * Histogram buckets (ms) follow the Prometheus default-ish spread so the
 * shape is familiar; percentiles can be approximated from bucket counts.
 */
export const LATENCY_BUCKETS_MS = [5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000] as const;

export interface MetricsSnapshot {
  uptimeSeconds: number;
  startedAt: string;
  requests: {
    total: number;
    byStatusClass: Record<string, number>;
    byRoute: Record<string, number>;
  };
  latencyMs: {
    count: number;
    sum: number;
    mean: number;
    max: number;
    buckets: Record<string, number>;
  };
  rateLimitRejections: number;
  upstreamErrors: number;
  upstreamRequests: number;
}

export class Metrics {
  private readonly startedAt = Date.now();
  private total = 0;
  private readonly byStatusClass = new Map<string, number>();
  private readonly byRoute = new Map<string, number>();
  private latencyCount = 0;
  private latencySum = 0;
  private latencyMax = 0;
  private readonly buckets = new Map<string, number>(
    [...LATENCY_BUCKETS_MS.map((b) => [`<=${b}`, 0] as const), ['+Inf', 0] as const],
  );
  private rateLimitRejections = 0;
  private upstreamErrors = 0;
  private upstreamRequests = 0;

  recordRequest(route: string, status: number, latencyMs: number): void {
    this.total += 1;
    const statusClass = `${Math.floor(status / 100)}xx`;
    this.byStatusClass.set(statusClass, (this.byStatusClass.get(statusClass) ?? 0) + 1);
    this.byRoute.set(route, (this.byRoute.get(route) ?? 0) + 1);

    this.latencyCount += 1;
    this.latencySum += latencyMs;
    this.latencyMax = Math.max(this.latencyMax, latencyMs);
    const bucket = LATENCY_BUCKETS_MS.find((b) => latencyMs <= b);
    const key = bucket === undefined ? '+Inf' : `<=${bucket}`;
    this.buckets.set(key, (this.buckets.get(key) ?? 0) + 1);
  }

  recordRateLimitRejection(): void {
    this.rateLimitRejections += 1;
  }

  recordUpstream(ok: boolean): void {
    this.upstreamRequests += 1;
    if (!ok) this.upstreamErrors += 1;
  }

  snapshot(): MetricsSnapshot {
    return {
      uptimeSeconds: Math.round((Date.now() - this.startedAt) / 1000),
      startedAt: new Date(this.startedAt).toISOString(),
      requests: {
        total: this.total,
        byStatusClass: Object.fromEntries(this.byStatusClass),
        byRoute: Object.fromEntries(this.byRoute),
      },
      latencyMs: {
        count: this.latencyCount,
        sum: Math.round(this.latencySum * 100) / 100,
        mean: this.latencyCount === 0 ? 0 : Math.round((this.latencySum / this.latencyCount) * 100) / 100,
        max: Math.round(this.latencyMax * 100) / 100,
        buckets: Object.fromEntries(this.buckets),
      },
      rateLimitRejections: this.rateLimitRejections,
      upstreamErrors: this.upstreamErrors,
      upstreamRequests: this.upstreamRequests,
    };
  }
}
