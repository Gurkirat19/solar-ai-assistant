import request from 'supertest';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { createApp } from '../src/app';
import { authHeader, makeConfig, startMockUpstream, type MockUpstream } from './helpers';

describe('proxy to FastAPI upstream', () => {
  let upstream: MockUpstream;

  beforeAll(async () => {
    upstream = await startMockUpstream();
  });
  afterAll(async () => {
    await upstream.close();
  });

  it('forwards method, path, query, body and request-id', async () => {
    const config = makeConfig({ upstreamUrl: upstream.url, upstreamApiKey: 'internal-key' });
    const { app } = createApp(config);
    const res = await request(app)
      .post('/api/inspect?source=line-1')
      .set(authHeader(config))
      .set('x-request-id', 'test-request-1234')
      .send({ camera_id: 'cam-01', threshold: 0.8, future_field: 'passes through' });

    expect(res.status).toBe(200);
    expect(res.headers['x-request-id']).toBe('test-request-1234');
    const captured = upstream.requests.at(-1);
    expect(captured?.method).toBe('POST');
    expect(captured?.url).toBe('/api/inspect?source=line-1');
    expect(captured?.headers['x-request-id']).toBe('test-request-1234');
    expect(captured?.headers['x-internal-api-key']).toBe('internal-key');
    expect(captured?.body).toMatchObject({ camera_id: 'cam-01', threshold: 0.8, future_field: 'passes through' });
  });

  it('rejects an out-of-range inspection threshold with 400 before proxying', async () => {
    const config = makeConfig({ upstreamUrl: upstream.url });
    const { app } = createApp(config);
    const before = upstream.requests.length;
    const res = await request(app).post('/api/inspect').set(authHeader(config)).send({ threshold: 1.5 });
    expect(res.status).toBe(400);
    expect(res.body.error.code).toBe('validation_error');
    expect(upstream.requests.length).toBe(before);
  });

  it('passes through upstream 4xx as upstream_client_error', async () => {
    const config = makeConfig({ upstreamUrl: upstream.url });
    const { app } = createApp(config);
    const res = await request(app).get('/api/missing/42').set(authHeader(config));
    expect(res.status).toBe(404);
    expect(res.body.error.code).toBe('upstream_client_error');
    expect(res.body.error.details.upstreamStatus).toBe(404);
  });

  it('maps upstream 5xx to 502 without leaking the upstream body', async () => {
    const config = makeConfig({ upstreamUrl: upstream.url });
    const { app } = createApp(config);
    const res = await request(app).get('/api/fail').set(authHeader(config));
    expect(res.status).toBe(502);
    expect(res.body.error.code).toBe('upstream_error');
    expect(JSON.stringify(res.body)).not.toContain('secret internals');
  });

  it('maps an upstream timeout to 504', async () => {
    const config = makeConfig({ upstreamUrl: upstream.url, upstreamTimeoutMs: 50 });
    const { app } = createApp(config);
    const res = await request(app).get('/api/slow').set(authHeader(config));
    expect(res.status).toBe(504);
    expect(res.body.error.code).toBe('upstream_timeout');
  });

  it('maps an unreachable upstream to 502 upstream_unavailable', async () => {
    // Port 1 on loopback: nothing listens there.
    const config = makeConfig({ upstreamUrl: 'http://127.0.0.1:1' });
    const { app } = createApp(config);
    const res = await request(app).get('/api/inspections').set(authHeader(config));
    expect(res.status).toBe(502);
    expect(res.body.error.code).toBe('upstream_unavailable');
  });
});
