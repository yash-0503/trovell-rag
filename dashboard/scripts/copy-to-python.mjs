/**
 * Copy the built dashboard into the Python package.
 *
 * The export lands in `trovell/static/dashboard/`, which is shipped
 * inside the wheel. The FastAPI app serves it at `/dashboard`.
 *
 * The assertions at the end matter: a partial export — one that
 * failed half way, or one whose output directory was stale — would
 * produce a wheel that installs cleanly and serves a dashboard that
 * 404s on every route. Failing the build is much cheaper than
 * finding that out from a user.
 */

import { cp, mkdir, rm, stat } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const dashboardRoot = join(here, '..');
const source = join(dashboardRoot, 'out');
const target = join(dashboardRoot, '..', 'trovell', 'static', 'dashboard');

async function exists(path) {
  try {
    await stat(path);
    return true;
  } catch {
    return false;
  }
}

if (!existsSync(source)) {
  console.error(`No export at ${source}. Run \`npm run build\` first.`);
  process.exit(1);
}

for (const required of ['index.html', '404.html']) {
  if (!existsSync(join(source, required))) {
    console.error(
      `The export at ${source} has no ${required}. That means the build did not ` +
        'finish — refusing to copy a partial export into the package.',
    );
    process.exit(1);
  }
}

await rm(target, { recursive: true, force: true });
await mkdir(target, { recursive: true });
await cp(source, target, { recursive: true });

console.log(`Copied the dashboard export to ${target}`);
