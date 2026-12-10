import type { NextFunction, Request, Response } from 'express';
import type { ZodType } from 'zod';
import { ApiError } from '../services/errors';

/**
 * Validates (and replaces) `req.body` with the parsed zod schema, so
 * downstream handlers only ever see well-typed, bounded input. Unknown
 * fields are stripped by zod's default object behaviour.
 */
export function validateBody<T>(schema: ZodType<T>) {
  return (req: Request, _res: Response, next: NextFunction): void => {
    const result = schema.safeParse(req.body);
    if (!result.success) {
      next(
        new ApiError(400, 'validation_error', 'Request body failed validation', {
          issues: result.error.issues.map((issue) => ({
            path: issue.path.join('.'),
            message: issue.message,
          })),
        }),
      );
      return;
    }
    req.body = result.data;
    next();
  };
}
