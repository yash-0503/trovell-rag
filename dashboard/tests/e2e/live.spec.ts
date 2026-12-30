/**
 * The live suite.
 *
 * The other specs mock the API at the network boundary. That is what
 * makes them fast and deterministic — and it is also what makes them
 * blind to the class of failure this suite exists for. The export's
 * layout and the FastAPI resolver disagreeing; the RSC payload served
 * with the wrong content type, so the client router degrades into a
 * full page load; an endpoint the shell calls that does not exist.
 * Each of those produces a perfect test run and a blank page in
 * production.
 *
 * So this suite runs against the real app: the real resolver, the
 * real SQLite store, the real metadata store, the real job queue and
 * the real worker. The only thing faked is the embedding endpoint,
 * which answers with deterministic vectors so a real ingest needs no
 * model weights and no network.
 *
 * It is not in the blocking CI gate — it needs a Python environment
 * and a built export. Run it with:
 *
 *     cd dashboard
 *     TROVELL_LIVE=1 npm run test:e2e -- --project=live
 */

import { expect, test } from '@playwright/test';

/**
 * A suffix that makes this run's names unique.
 *
 * Playwright reuses a server that is already running, so the live
 * suite cannot assume a fresh corpus: a second run against the same
 * server would try to create a knowledge base that already exists,
 * and the server would answer 409 — a failure that says nothing
 * about the dashboard.
 */
const RUN = Date.now().toString(36).slice(-6);

/** A document small enough to parse in one chunk, and about the
 *  thing the dashboard is for: a policy someone has to find. */
const NOTE = [
  'The retention policy keeps audit logs for ninety days.',
  'Escalation goes to the on-call engineer, then to the platform lead.',
].join('\n\n');

test('the real app serves the shell with its stylesheet', async ({ page }) => {
  const failures: string[] = [];
  page.on('pageerror', (error) => failures.push(error.message));

  const stylesheets: { url: string; status: number; type: string }[] = [];
  page.on('response', (response) => {
    if (response.url().includes('/_next/static/') && response.url().endsWith('.css')) {
      stylesheets.push({
        url: response.url(),
        status: response.status(),
        type: response.headers()['content-type'] ?? '',
      });
    }
  });

  await page.goto('/dashboard/overview');

  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();

  // The stylesheet has to arrive, and it has to arrive as CSS. A
  // shell without it is a page of unstyled text that a screenshot
  // review would catch and a DOM assertion would not.
  expect(stylesheets.length).toBeGreaterThan(0);
  for (const sheet of stylesheets) {
    expect(sheet.status, `${sheet.url} should be served`).toBe(200);
    expect(sheet.type).toContain('text/css');
  }

  // And it has to be applied. The paper ground is a token, not a
  // literal, so this only holds if the stylesheet was parsed.
  await expect
    .poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor))
    .toBe('rgb(237, 230, 214)');

  expect(failures).toEqual([]);
});

test('the RSC payload is served as plain text', async ({ page }) => {
  // This is the resolver's contract, and it is what makes an in-app
  // navigation a navigation rather than a reload: the client router
  // fetches the route's `.txt` payload, and it only accepts it as
  // text/plain.
  const response = await page.request.get('/dashboard/overview.txt');

  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toContain('text/plain');
});

test('an in-app navigation does not reload the page', async ({ page }) => {
  await page.goto('/dashboard/overview');
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();

  // A marker on the window survives a client-side navigation and does
  // not survive a page load. That is the whole difference between the
  // payload being served correctly and the router falling back to a
  // full reload — and it is invisible to a screenshot.
  await page.evaluate(() => {
    (window as unknown as Record<string, string>).__trovellLiveMarker = 'kept';
  });

  const nav = page.getByRole('navigation', { name: 'Sections' });
  await nav.getByRole('link', { name: 'Documents' }).click();

  await expect(page.getByRole('heading', { name: 'Documents' })).toBeVisible();
  await expect(page).toHaveURL(/\/dashboard\/documents$/);

  expect(
    await page.evaluate(() => (window as unknown as Record<string, string>).__trovellLiveMarker),
  ).toBe('kept');
});

test('the shell talks to the real API', async ({ page }) => {
  await page.goto('/dashboard/overview');

  // The badge says what the server says about itself. A server with
  // no key is a server whose endpoints are open, and the dashboard
  // has to say so rather than let the reader assume otherwise.
  await expect(page.getByText('This server has no API key set')).toBeVisible();

  // The metric strip is the real overview, not a fixture: the numbers
  // come from the metadata store.
  const metrics = page.locator('[data-slot="metric-strip"]');
  await expect(metrics.getByText('Documents', { exact: true })).toBeVisible();
  await expect(metrics.getByText('Knowledge bases', { exact: true })).toBeVisible();
});

test('the overview numbers are the numbers the API returns', async ({ page }) => {
  await page.goto('/dashboard/overview');

  const metrics = page.locator('[data-slot="metric-strip"]');
  await expect(metrics).toBeVisible();

  // What the page says, read off the DOM: every cell is a label and
  // a value, in that order.
  const shown = await metrics.locator(':scope > div').evaluateAll((cells) =>
    cells.map((cell) => {
      const spans = cell.querySelectorAll('span');
      return {
        label: (spans[0]?.textContent ?? '').trim(),
        value: (spans[1]?.textContent ?? '').trim(),
      };
    }),
  );

  // What the API says. The same request the page made.
  const overview = await (await page.request.get('/api/stats/overview')).json();
  const totals = overview.totals;

  const valueOf = (label: string) => shown.find((cell) => cell.label === label)?.value;

  expect(valueOf('Documents')).toBe(String(totals.documents));
  expect(valueOf('Knowledge bases')).toBe(String(totals.knowledge_bases));
  expect(valueOf('Chunks')).toBe(String(totals.chunks));
});

test('the observability durations are the durations the API recorded', async ({ page }) => {
  // A search, so the server records a request with stages.
  const search = await page.request.post('/search', {
    data: { query: 'retention policy', top_k: 3 },
  });
  expect(search.ok()).toBe(true);

  // The recorded request, from the API.
  //
  // The writer is a background thread with a queue, so the span is
  // not in the table the instant the response comes back. Polling for
  // it is not a workaround — it is what the product does too.
  await expect
    .poll(
      async () => {
        const listing = await (await page.request.get('/api/events?limit=50')).json();
        return listing.events.some(
          (event: { operation: string | null; stage: string }) =>
            event.operation === 'POST /search' && event.stage === 'http',
        );
      },
      { timeout: 15_000, message: 'the search should have been recorded' },
    )
    .toBe(true);

  const listing = await (await page.request.get('/api/events?limit=50')).json();
  const http = listing.events.find(
    (event: { operation: string | null; stage: string }) =>
      event.operation === 'POST /search' && event.stage === 'http',
  );
  expect(http, 'the search should have been recorded').toBeTruthy();

  const detail = await (await page.request.get(`/api/events/${http.event_id}`)).json();
  const siblings: { stage: string; duration_ms: number | null }[] =
    detail.request?.events ?? [];

  // The per-stage totals the page is about to draw, computed the way
  // the page computes them — `formatDuration` in `src/lib/format.ts`.
  const totals = new Map<string, number>();
  for (const event of siblings) {
    totals.set(event.stage, (totals.get(event.stage) ?? 0) + (event.duration_ms ?? 0));
  }
  expect(totals.size, 'the request should have stages').toBeGreaterThan(0);

  await page.goto(`/dashboard/observability?event=${http.event_id}`);

  // The panel opens on the event, and its Timeline tab draws one row
  // per stage with that stage's total.
  await expect(page.getByRole('tab', { name: 'Timeline' })).toBeVisible();

  const panel = page.getByRole('tabpanel');
  await expect(panel).toBeVisible();

  const drawn = await panel
    .locator('[data-numeric]')
    .evaluateAll((nodes) => nodes.map((node) => (node.textContent ?? '').trim()));

  for (const [stage, total] of totals) {
    expect(drawn, `the ${stage} stage's duration should be on the page`).toContain(
      formatDuration(total),
    );
  }
});

/** The duration, the way `src/lib/format.ts` writes it.
 *
 *  Mirrored rather than imported: the test is about the *server's*
 *  numbers reaching the screen, so the formatting has to be checked
 *  against what the page independently produces. */
function formatDuration(ms: number): string {
  if (ms < 1) return '<1 ms';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes}m ${seconds}s`;
}

test('a knowledge base can be created against the real API', async ({ page }) => {
  await page.goto('/dashboard/knowledge-bases');

  await page.getByRole('button', { name: 'New knowledge base' }).click();
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill(`Live Runbooks ${RUN}`);
  await page.getByRole('button', { name: 'Create', exact: true }).click();

  await expect(page.getByText(`Created “Live Runbooks ${RUN}”`)).toBeVisible();

  // And it survives the round trip — the list is read back from the
  // server, not from the optimistic update.
  await page.reload();
  await expect(page.getByRole('button', { name: `Live Runbooks ${RUN}`, exact: true })).toBeVisible();
});

test.describe.serial('the corpus, end to end', () => {
  /** The id of the document the first test ingested. The second test
   *  asserts that the retrieval found *that* document, so the two
   *  have to be one run — and a serial group is the way to say so. */
  let docId = '';

  test('a document can be ingested and read back', async ({ page }) => {
    await page.goto('/dashboard/documents');

    await page.getByRole('button', { name: 'Upload documents' }).click();
    await page.getByLabel('Files').setInputFiles({
      name: `live-note-${RUN}.txt`,
      mimeType: 'text/plain',
      buffer: Buffer.from(NOTE, 'utf-8'),
    });
    await page.getByRole('button', { name: 'Upload', exact: true }).click();

    // The document goes through the real queue and the real worker, so
    // it starts as pending and ends up complete. The wait is the
    // worker's; there is no shortcut for it.
    const row = page.getByRole('button', { name: `live-note-${RUN}.txt`, exact: true });
    await expect(row).toBeVisible({ timeout: 30_000 });

    await row.click();
    await expect(page.getByRole('heading', { name: `live-note-${RUN}.txt` })).toBeVisible();

    // The chunk the worker wrote is there, and it is the text that
    // was uploaded.
    await page.getByRole('tab', { name: 'Parsed content' }).click();
    await expect(page.getByText('retention policy', { exact: false }).first()).toBeVisible();

    await page.getByRole('tab', { name: 'Chunks' }).click();
    await expect(page.getByRole('row', { name: /paragraph/ })).toBeVisible();

    // The document's id is in the URL — the URL is the state.
    await expect(page).toHaveURL(/doc=/);
    docId = new URL(page.url()).searchParams.get('doc') ?? '';
    expect(docId).not.toBe('');
  });

  test('the playground retrieves the real chunk', async ({ page }) => {
    await page.goto('/dashboard/playground');

    await page.getByRole('textbox', { name: 'Query', exact: true }).fill('retention policy');
    await page.getByRole('button', { name: 'Search', exact: true }).click();

    // The result is the real one: the chunk the worker embedded from
    // the file the previous test uploaded, found by the document's own
    // id.
    await expect(page.getByText(docId).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText(/retention policy/).first()).toBeVisible();
  });
});
