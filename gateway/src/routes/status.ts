import { Router } from 'express';

/** Small self-contained status page at / — no external assets. */
const PAGE = `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solar AI Assistant Gateway</title>
<style>
  body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#0f1419;color:#e6edf3}
  main{max-width:720px;margin:0 auto;padding:48px 20px}
  h1{font-size:28px;margin:0 0 4px} .sub{color:#8b949e;margin:0 0 28px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
  .card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:16px}
  .card b{display:block;font-size:22px;margin-top:4px}.card span{color:#8b949e;font-size:13px}
  .ok{color:#3fb950}.bad{color:#f85149} code{background:#21262d;padding:2px 6px;border-radius:6px}
  ul{color:#c9d1d9;line-height:1.9}
</style></head><body><main>
<h1>Solar AI Assistant Gateway</h1>
<p class="sub">TypeScript + Express front door for the Python solar-energy service — JWT auth, rate limiting, validation, observability.</p>
<div class="grid">
  <div class="card"><span>Gateway</span><b id="health">…</b></div>
  <div class="card"><span>Upstream (FastAPI)</span><b id="upstream">…</b></div>
  <div class="card"><span>Uptime</span><b id="uptime">…</b></div>
  <div class="card"><span>Requests</span><b id="requests">…</b></div>
  <div class="card"><span>Mean latency</span><b id="latency">…</b></div>
  <div class="card"><span>Rate-limit rejections</span><b id="rejections">…</b></div>
</div>
<h2>Endpoints</h2>
<ul>
  <li><code>POST /auth/login</code> — get a JWT (demo user, see README)</li>
  <li><code>/api/*</code> — authenticated proxy to the solar assistant service</li>
  <li><code>GET /health</code> · <code>GET /ready</code> · <code>GET /metrics</code></li>
</ul>
<script>
async function refresh(){
  try{
    const [h,r,m]=await Promise.all([fetch('/health'),fetch('/ready'),fetch('/metrics')]);
    const hj=await h.json(), rj=await r.json(), mj=await m.json();
    const set=(id,v,cls)=>{const e=document.getElementById(id);e.textContent=v;if(cls)e.className=cls};
    set('health',hj.status,hj.status==='ok'?'ok':'bad');
    set('upstream',rj.upstream,rj.upstream==='ok'?'ok':'bad');
    set('uptime',hj.uptimeSeconds+'s');
    set('requests',mj.requests.total);
    set('latency',mj.latencyMs.mean+' ms');
    set('rejections',mj.rateLimitRejections);
  }catch(e){document.getElementById('health').textContent='unreachable'}
}
refresh(); setInterval(refresh,5000);
</script></main></body></html>`;

export function statusRouter(): Router {
  const router = Router();
  router.get('/', (_req, res) => {
    res.type('html').send(PAGE);
  });
  return router;
}
