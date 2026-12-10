import type { AppConfig } from '../config/env';
import { ApiError } from './errors';
import type { Logger } from './logger';
import type { Metrics } from './metrics';

/**
 * Proxy client for the Solar AI Assistant Python (FastAPI) solar assistant service.
 *
 * Responsibilities:
 *  - keep any internal upstream key server-side (clients authenticate to
 *    the gateway with a JWT; they never see internal credentials);
 *  - bound every call with a timeout so a hung upstream cannot pile up
 *    gateway connections;
 *  - propagate the request id so gateway and upstream logs can be joined;
 *  - map upstream failures to stable gateway errors instead of leaking
 *    raw provider responses (which may contain account details).
 */
export interface UpstreamResult {
  status: number;
  body: unknown;
}

export class UpstreamClient {
  constructor(
    private readonly config: AppConfig,
    private readonly metrics: Metrics,
    private readonly logger: Logger,
  ) {}

  async forward(method: string, path: string, payload: unknown, requestId: string): Promise<UpstreamResult> {
    return this.request(method, path, payload, requestId);
  }

  private async request(
    method: string,
    path: string,
    payload: unknown,
    requestId: string,
  ): Promise<UpstreamResult> {
    const url = `${this.config.upstreamUrl}${path}`;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.config.upstreamTimeoutMs);
    const started = Date.now();

    let response: Response;
    try {
      response = await fetch(url, {
        method,
        signal: controller.signal,
        headers: {
          'content-type': 'application/json',
          'x-request-id': requestId,
          ...(this.config.upstreamApiKey ? { 'x-internal-api-key': this.config.upstreamApiKey } : {}),
        },
        ...(payload !== undefined ? { body: JSON.stringify(payload) } : {}),
      });
    } catch (err) {
      this.metrics.recordUpstream(false);
      const isTimeout = err instanceof Error && err.name === 'AbortError';
      this.logger.warn('upstream request failed', {
        requestId,
        path,
        reason: isTimeout ? 'timeout' : 'network',
        latencyMs: Date.now() - started,
      });
      if (isTimeout) {
        throw new ApiError(504, 'upstream_timeout', `Solar AI Assistant upstream service did not respond within ${this.config.upstreamTimeoutMs}ms`);
      }
      throw new ApiError(502, 'upstream_unavailable', 'Solar AI Assistant upstream service is unreachable');
    } finally {
      clearTimeout(timer);
    }

    const text = await response.text();
    let body: unknown = null;
    if (text.length > 0) {
      try {
        body = JSON.parse(text) as unknown;
      } catch {
        body = { raw: text.slice(0, 500) };
      }
    }

    const latencyMs = Date.now() - started;
    if (response.ok) {
      this.metrics.recordUpstream(true);
      this.logger.info('upstream request ok', { requestId, path, status: response.status, latencyMs });
      return { status: response.status, body };
    }

    this.metrics.recordUpstream(false);
    this.logger.warn('upstream returned error', { requestId, path, status: response.status, latencyMs });

    // Client errors from the upstream (invalid image, unknown resource id) are the
    // caller's fault, so pass the status through with a sanitised body.
    // Upstream 5xx / auth failures are gateway problems from the client's
    // point of view — report 502 without leaking provider internals.
    if (response.status >= 400 && response.status < 500 && response.status !== 401 && response.status !== 403) {
      throw new ApiError(response.status, 'upstream_client_error', 'Upstream rejected the request', {
        upstreamStatus: response.status,
        upstreamBody: body,
      });
    }
    throw new ApiError(502, 'upstream_error', 'Solar AI Assistant upstream service returned an error', {
      upstreamStatus: response.status,
    });
  }
}
