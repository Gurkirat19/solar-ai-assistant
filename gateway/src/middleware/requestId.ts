import { randomUUID } from 'node:crypto';
import type { NextFunction, Request, Response } from 'express';

/**
 * Assigns every request an id: the caller's `x-request-id` when it looks
 * sane (so traces can span services), otherwise a fresh UUID. The id is
 * echoed in the response header, included in every log line and error
 * body, and forwarded to the upstream.
 */
const SAFE_REQUEST_ID = /^[A-Za-z0-9._-]{8,128}$/;

export function requestIdMiddleware(req: Request, res: Response, next: NextFunction): void {
  const incoming = req.header('x-request-id');
  req.requestId = incoming !== undefined && SAFE_REQUEST_ID.test(incoming) ? incoming : randomUUID();
  res.setHeader('x-request-id', req.requestId);
  next();
}
