import type { NextFunction, Request, Response } from 'express';
import jwt from 'jsonwebtoken';
import { ApiError } from '../services/errors';

/** Verifies `Authorization: Bearer <JWT>` and attaches `req.user`. */
export function authMiddleware(jwtSecret: string) {
  return (req: Request, _res: Response, next: NextFunction): void => {
    const header = req.header('authorization');
    if (header === undefined || !header.startsWith('Bearer ')) {
      next(new ApiError(401, 'unauthorized', 'Missing or malformed Authorization header'));
      return;
    }
    const token = header.slice('Bearer '.length).trim();
    try {
      const payload = jwt.verify(token, jwtSecret, { algorithms: ['HS256'] });
      if (typeof payload === 'string' || typeof payload.sub !== 'string') {
        throw new Error('unexpected token payload');
      }
      req.user = {
        sub: payload.sub,
        email: typeof payload.email === 'string' ? payload.email : '',
      };
      next();
    } catch (err) {
      const expired = err instanceof jwt.TokenExpiredError;
      next(
        new ApiError(
          401,
          expired ? 'token_expired' : 'invalid_token',
          expired ? 'Token has expired' : 'Token is invalid',
        ),
      );
    }
  };
}
