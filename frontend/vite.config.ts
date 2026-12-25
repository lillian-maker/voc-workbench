import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

const API_TARGET = process.env.VOC_API_TARGET || 'http://127.0.0.1:8787';
const DEV_WARM_TOKEN = 'sage_internal_dev_token';
const WARM_PATHS = [
  '/api/v1/workbench/overview?all=1',
  '/api/v1/workbench/products',
  '/api/v1/workbench/actions',
  '/api/v1/workbench/reports',
  '/api/v1/workbench/reports/templates',
  '/api/v1/workbench/connections',
  '/api/v1/workbench/uploads',
  '/api/v1/workbench/filters',
  '/api/v1/workbench/expert-auth',
  '/api/v1/workbench/themes?product_scope=all',
];

function workbenchDevReadCache(): Plugin {
  const cache = new Map<string, { body: Buffer; contentType: string }>();
  const inflight = new Map<string, Promise<{ status: number; body: Buffer; contentType: string } | null>>();

  const fetchUpstream = (url: string, authHeader: string) => {
    const key = `${url}|${authHeader}`;
    const existing = inflight.get(key);
    if (existing) return existing;

    const p = fetch(`${API_TARGET}${url}`, {
      headers: authHeader ? { Authorization: authHeader } : undefined,
    })
      .then(async (res) => {
        const body = Buffer.from(await res.arrayBuffer());
        const contentType = res.headers.get('content-type') || 'application/json; charset=utf-8';
        if (res.status === 200) {
          cache.set(key, { body, contentType });
        }
        return { status: res.status, body, contentType };
      })
      .catch(() => null)
      .finally(() => {
        inflight.delete(key);
      });

    inflight.set(key, p);
    return p;
  };

  return {
    name: 'workbench-dev-read-cache',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = req.url || '';
        const method = (req.method || 'GET').toUpperCase();
        if (!url.startsWith('/api/')) {
          next();
          return;
        }
        if (method !== 'GET') {
          if (!url.startsWith('/api/v1/workbench/query') && !url.startsWith('/api/v1/auth/')) {
            cache.clear();
          }
          next();
          return;
        }
        if (!url.startsWith('/api/v1/workbench/')) {
          next();
          return;
        }
        const authHeader = String(req.headers.authorization || '');
        const key = `${url}|${authHeader}`;
        const hit = cache.get(key);
        if (hit) {
          res.statusCode = 200;
          res.setHeader('Content-Type', hit.contentType);
          res.setHeader('X-Dev-Cache', 'HIT');
          res.end(hit.body);
          return;
        }
        void fetchUpstream(url, authHeader).then((result) => {
          if (!result) {
            next();
            return;
          }
          res.statusCode = result.status;
          res.setHeader('Content-Type', result.contentType);
          res.setHeader('X-Dev-Cache', 'MISS');
          res.end(result.body);
        });
      });

      const timer = setTimeout(() => {
        for (const p of WARM_PATHS) {
          void fetchUpstream(p, `Bearer ${DEV_WARM_TOKEN}`);
        }
      }, 150);
      timer.unref?.();
    },
  };
}

export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [react(), workbenchDevReadCache()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/react') || id.includes('node_modules/react-dom')) {
            return 'vendor-react';
          }
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: API_TARGET,
        changeOrigin: true,
      },
    },
  },
});
