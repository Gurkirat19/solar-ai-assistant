import jwt from 'jsonwebtoken';
import request from 'supertest';
import { describe, expect, it } from 'vitest';
import { createApp } from '../src/app';
import { makeConfig } from './helpers';

describe('auth', () => {
  it('logs in the demo user and returns a JWT', async () => {
    const { app } = createApp(makeConfig());
    const res = await request(app)
      .post('/auth/login')
      .send({ email: 'demo@example.com', password: 'demo-password-change-me' });
    expect(res.status).toBe(200);
    expect(res.body.tokenType).toBe('Bearer');
    const payload = jwt.verify(res.body.token as string, makeConfig().jwtSecret) as jwt.JwtPayload;
    expect(payload.sub).toBe('demo@example.com');
  });

  it('rejects a wrong password with 401 invalid_credentials', async () => {
    const { app } = createApp(makeConfig());
    const res = await request(app).post('/auth/login').send({ email: 'demo@example.com', password: 'wrong-password' });
    expect(res.status).toBe(401);
    expect(res.body.error.code).toBe('invalid_credentials');
    expect(res.body.error.requestId).toBeTruthy();
  });

  it('rejects a malformed login body with 400 validation_error', async () => {
    const { app } = createApp(makeConfig());
    const res = await request(app).post('/auth/login').send({ email: 'not-an-email' });
    expect(res.status).toBe(400);
    expect(res.body.error.code).toBe('validation_error');
    expect(res.body.error.details.issues.length).toBeGreaterThan(0);
  });

  it('rejects /api requests without a token', async () => {
    const { app } = createApp(makeConfig());
    const res = await request(app).get('/api/inspections');
    expect(res.status).toBe(401);
    expect(res.body.error.code).toBe('unauthorized');
  });

  it('rejects an invalid token', async () => {
    const { app } = createApp(makeConfig());
    const res = await request(app).get('/api/inspections').set('authorization', 'Bearer not-a-real-token');
    expect(res.status).toBe(401);
    expect(res.body.error.code).toBe('invalid_token');
  });

  it('rejects an expired token with token_expired', async () => {
    const config = makeConfig();
    const { app } = createApp(config);
    const expired = jwt.sign({ email: config.demoUserEmail }, config.jwtSecret, {
      subject: config.demoUserEmail,
      expiresIn: '-10s',
      algorithm: 'HS256',
    });
    const res = await request(app).get('/api/inspections').set('authorization', `Bearer ${expired}`);
    expect(res.status).toBe(401);
    expect(res.body.error.code).toBe('token_expired');
  });
});
