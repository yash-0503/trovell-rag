/**
 * A static server for the dashboard export.
 *
 * It mirrors the FastAPI resolver exactly — the same file lookup,
 * the same `.txt` payloads served as `text/plain`, the same 404
 * behaviour. The Playwright tests run against this, so a change to
 * the resolver that the tests do not catch is a change the tests
 * would not have caught.
 *
 * The algorithm is specified once, here, and implemented twice: once
 * in Python (`trovell/dashboard.py`) and once here. The two must
 * agree, or the dashboard works in the tests and not in the product.
 */

import { createServer } from 'node:http';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { join, normalize, resolve } from 'node:path';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', 'out');
const prefix = '/dashboard';
const port = Number(process.env.PORT || 3100);

function resolveFile(path) {
  const relative = path.replace(/^\/+/, '');
  if (!relative || relative === 'index.html') return join(root, 'index.html');
  const candidate = resolve(join(root, relative));
  // A path that walks out of the export is refused outright.
  if (!candidate.startsWith(resolve(root))) return null;
  if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  if (existsSync(candidate) && statSync(candidate).isDirectory()) {
    const sibling = candidate.replace(/\/$/, '') + '.html';
    if (existsSync(sibling)) return sibling;
  }
  return null;
}

function contentType(file) {
  if (file.endsWith('.txt')) return 'text/plain; charset=utf-8';
  if (file.endsWith('.html')) return 'text/html; charset=utf-8';
  if (file.endsWith('.js')) return 'text/javascript; charset=utf-8';
  if (file.endsWith('.css')) return 'text/css; charset=utf-8';
  if (file.endsWith('.json')) return 'application/json; charset=utf-8';
  if (file.endsWith('.svg')) return 'image/svg+xml';
  if (file.endsWith('.woff2')) return 'font/woff2';
  return 'application/octet-stream';
}

createServer((request, response) => {
  const url = new URL(request.url, `http://localhost:${port}`);
  if (process.env.LOG_REQUESTS) console.log(`  -> ${url.pathname}`);
  if (!url.pathname.startsWith(prefix)) {
    response.writeHead(404, { 'Content-Type': 'text/plain' });
    response.end('not found');
    return;
  }

  const path = url.pathname.slice(prefix.length);
  const file = resolveFile(path);

  if (!file) {
    const notFound = join(root, '404.html');
    if (existsSync(notFound)) {
      response.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8' });
      response.end(readFileSync(notFound));
    } else {
      response.writeHead(404, { 'Content-Type': 'text/plain' });
      response.end('not found');
    }
    return;
  }

  const isAsset = file.includes(`${join('_next', 'static')}`);
  response.writeHead(200, {
    'Content-Type': contentType(file),
    'Cache-Control': isAsset
      ? 'public, max-age=31536000, immutable'
      : file.endsWith('.html')
        ? 'no-cache'
        : 'public, max-age=0, must-revalidate',
  });
  response.end(readFileSync(file));
}).listen(port, () => {
  console.log(`Serving the dashboard export at http://localhost:${port}${prefix}`);
});
