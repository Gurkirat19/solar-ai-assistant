import { Router } from 'express';
import jwt from 'jsonwebtoken';
import { z } from 'zod';
import type { AppConfig } from '../config/env';
import { validateBody } from '../middleware/validate';
import { ApiError } from '../services/errors';
import { verifyPassword } from '../services/password';

export const loginSchema = z.object({
  email: z.string().email().max(254),
  password: z.string().min(1).max(256),
});

/**
 * POST /auth/login — exchanges the env-configured demo user's credentials
 * (password stored only as a scrypt hash) for a short-lived JWT.
 * In a real deployment this is where a user store / IdP would plug in;
 * the gateway only cares that a valid JWT comes back.
 */
export function authRouter(config: AppConfig): Router {
  const router = Router();

  router.post('/login', validateBody(loginSchema), (req, res, next) => {
    const { email, password } = req.body as z.infer<typeof loginSchema>;
    const emailOk = email.toLowerCase() === config.demoUserEmail;
    // Always run the (expensive) verify, even for a wrong email, so
    // response timing does not reveal which half was wrong.
    const passwordOk = verifyPassword(password, config.demoUserPasswordHash);
    if (!emailOk || !passwordOk) {
      next(new ApiError(401, 'invalid_credentials', 'Email or password is incorrect'));
      return;
    }

    const token = jwt.sign({ email: config.demoUserEmail }, config.jwtSecret, {
      subject: config.demoUserEmail,
      expiresIn: config.jwtExpiresIn as unknown as number, // e.g. '1h' — jsonwebtoken accepts ms-style strings
      algorithm: 'HS256',
    });
    res.json({ token, tokenType: 'Bearer', expiresIn: config.jwtExpiresIn });
  });

  return router;
}
