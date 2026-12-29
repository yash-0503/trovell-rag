import { defineConfig, devices } from '@playwright/test';
import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * The Playwright configuration.
 *
 * The default project runs against the mocked API: the tests are
 * fast, hermetic and deterministic, which matters more than realism
 * when the backend is still moving.
 *
 * The `live` project runs the same journey against a real FastAPI
 * with a stub embedder. It is not in the blocking CI gate — a real
 * ingest needs a real embedding endpoint, and the in-process ONNX
 * embedder pulls model weights that are too heavy and too
 * non-deterministic for CI.
 */

const here = dirname(fileURLToPath(import.meta.url));

/** Where the live server listens, and where the live project looks
 *  for it. The two have to agree, so both come from here. */
const livePort = process.env.TROVELL_LIVE_PORT || '3199';
const liveUrl = process.env.DASHBOARD_LIVE_URL || `http://127.0.0.1:${livePort}`;

/** The Python that runs the live server.
 *
 *  The repository's own virtualenv if there is one — the live server
 *  imports trovell, so it needs an interpreter that can find the
 *  package — and whatever is on the PATH otherwise. */
const python = existsSync(join(here, '..', 'venv', 'bin', 'python'))
  ? '../venv/bin/python'
  : 'python3';

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI ? 'github' : [['list']],

  use: {
    baseURL: process.env.DASHBOARD_URL || 'http://localhost:3100/dashboard',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },

  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
      // The live spec needs the real app; it runs in its own project.
      testIgnore: /live\.spec\.ts/,
    },
    {
      // A phone-sized viewport. The tables become card lists here;
      // a test asserts it, because a horizontally scrolling eight
      // column grid on a phone is a common and easy miss.
      name: 'mobile',
      use: { ...devices['Pixel 5'] },
      testMatch: /responsive\.spec\.ts/,
    },
    {
      // The responsive spec also runs on a desktop viewport, for
      // the half of it that is about the wide layout.
      name: 'responsive-wide',
      use: { ...devices['Desktop Chrome'] },
      testMatch: /responsive\.spec\.ts/,
    },
    // The live project exists only when it is asked for. Without
    // `TROVELL_LIVE=1` there is no real app to run against, and a
    // project that cannot pass is worse than no project at all.
    ...(process.env.TROVELL_LIVE
      ? [
          {
            name: 'live',
            testMatch: /live\.spec\.ts/,
            // The origin, without the base path: the live project
            // navigates to the same `/dashboard/...` URLs as the
            // others, and the resolver — not the base path — is what
            // is under test.
            use: { ...devices['Desktop Chrome'], baseURL: liveUrl },
          },
        ]
      : []),
  ],

  webServer: process.env.TROVELL_LIVE
    ? {
        // The export is rebuilt and copied into the package first:
        // the live suite tests what the FastAPI app serves, and the
        // app serves `trovell/static/dashboard/`, not `out/`.
        command:
          process.env.TROVELL_LIVE_COMMAND ||
          `npm run build && npm run build:python && ${python} ../scripts/live_dashboard_server.py`,
        url: `${liveUrl}/dashboard/overview`,
        reuseExistingServer: !process.env.CI,
        timeout: 180_000,
      }
    : {
        command: 'npm run build && npm run serve',
        url: 'http://localhost:3100/dashboard/overview',
        reuseExistingServer: !process.env.CI,
        timeout: 180_000,
      },
});
