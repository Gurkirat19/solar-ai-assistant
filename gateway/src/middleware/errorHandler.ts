import type { NextFunction, Request, Response } from 'express';
import { ApiError } from '../services/errors';
import type { Logger } from '../services/logger';

/**
 * Single error shape for the whole API:
 * `{ error: { code, message, details?, requestId } }`
 */
export function errorHandlerMiddleware(logger: Logger) {
  return (err: unknown, req: Request, res: Response, _next: NextFunction): void => {
    // Malformed JSON from express.json()
    if (err instanceof SyntaxError && 'body' in err) {
      res.status(400).json({
        error: { code: 'invalid_json', message: 'Request body is not valid JSON', requestId: req.requestId },
      });
      return;
    }

    if (err instanceof ApiError) {
      if (err.status >= 500) {
        logger.error('request failed', { requestId: req.requestId, code: err.code, message: err.message });
      }
      res.status(err.status).json({
        error: {
          code: err.code,
          message: err.message,
          ...(err.details !== undefined ? { details: err.details } : {}),
          requestId: req.requestId,
        },
      });
      return;
    }

    logger.error('unhandled error', {
      requestId: req.requestId,
      error: err instanceof Error ? err.message : String(err),
      stack: err instanceof Error ? err.stack : undefined,
    });
    res.status(500).json({
      error: { code: 'internal_error', message: 'Internal server error', requestId: req.requestId },
    });
  };
}

export function notFoundMiddleware(req: Request, _res: Response, next: NextFunction): void {
  next(new ApiError(404, 'not_found', `No route for ${req.method} ${req.path}`));
}
