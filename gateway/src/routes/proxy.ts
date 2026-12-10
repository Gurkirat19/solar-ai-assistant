import { Router } from 'express';
import { z } from 'zod';
import { ApiError } from '../services/errors';
import type { UpstreamClient } from '../services/upstream';

/**
 * Proxy for /api/* → the Solar AI Assistant FastAPI service, preserving method,
 * path and query string (e.g. POST /api/inspect, GET /api/inspections).
 *
 * Validation strategy: the gateway validates what it owns — auth, rate
 * limits, body shape/size — and type-checks known inspection fields when
 * present, while passing unknown fields through untouched so the Python
 * service can evolve its schema without a gateway redeploy. The upstream
 * remains the authority on domain validation.
 */
const inspectionBodySchema = z
  .object({
    image_base64: z.string().min(1).max(7_000_000).optional(),
    image_url: z.string().url().max(2048).optional(),
    camera_id: z.string().min(1).max(128).optional(),
    line_id: z.string().min(1).max(128).optional(),
    threshold: z.number().min(0).max(1).optional(),
  })
  .passthrough();

const genericBodySchema = z.union([z.record(z.unknown()), z.array(z.unknown())]);

function validateProxyBody(method: string, path: string, body: unknown): unknown {
  if (method === 'GET' || method === 'HEAD' || method === 'DELETE') return undefined;
  if (body === undefined || body === null || (typeof body === 'object' && Object.keys(body).length === 0)) {
    return undefined;
  }
  const isInspectionCreate =
    method === 'POST' && (path === '/api/inspect' || path === '/api/inspections' || path.startsWith('/api/inspect/'));
  const schema = isInspectionCreate ? inspectionBodySchema : genericBodySchema;
  const result = schema.safeParse(body);
  if (!result.success) {
    throw new ApiError(400, 'validation_error', 'Request body failed validation', {
      issues: result.error.issues.map((issue) => ({ path: issue.path.join('.'), message: issue.message })),
    });
  }
  return result.data;
}

export function proxyRouter(upstream: UpstreamClient): Router {
  const router = Router();

  router.all('*', async (req, res, next) => {
    try {
      // req.originalUrl keeps the full /api/... path + query string.
      const path = req.originalUrl;
      const body = validateProxyBody(req.method, req.path === '/' ? '/api' : `/api${req.path}`, req.body);
      const result = await upstream.forward(req.method, path, body, req.requestId);
      res.status(result.status).json(result.body);
    } catch (err) {
      next(err);
    }
  });

  return router;
}
