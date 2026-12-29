import { defineConfig, devices } from '@playwright/test';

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
    {
      name: 'live',
      testMatch: /live\.spec\.ts/,
      use: { ...devices['Desktop Chrome'] },
    },
  ],

  webServer: process.env.TROVELL_LIVE
    ? undefined
    : {
        command: 'npm run build && npm run serve',
        url: 'http://localhost:3100/dashboard/overview',
        reuseExistingServer: !process.env.CI,
        timeout: 180_000,
      },
});
