/**
 * The journey.
 *
 * The nine steps the dashboard has to make possible, in order, one
 * test each. A developer should be able to create a knowledge base,
 * configure a store, upload a document, watch its ingestion, inspect
 * its parsed content and chunks, run a retrieval query, inspect the
 * results, debug a failure, and configure the pipeline — without
 * hand-crafting an API call.
 */

import { expect, test } from '@playwright/test';

import { DOC_POLICY, KB_HANDBOOK, mockApi } from '../fixtures/api';

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

test('the dashboard root opens the overview', async ({ page }) => {
  await page.goto('/dashboard');

  // The root is a redirect, and the redirect must not carry the
  // basePath: the router prepends `/dashboard` itself, so a path that
  // already has it lands on `/dashboard/dashboard/overview` — which is
  // the 404 page, not the overview.
  await expect(page).toHaveURL(/\/dashboard\/overview$/);
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
});

test('the overview shows the corpus', async ({ page }) => {
  await page.goto('/dashboard/overview');

  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
  // The numbers are the point of the page. The labels are scoped to
  // the metric strip, because "Knowledge bases" is also a sidebar
  // link and "Documents" is also a page title.
  const metrics = page.locator('[data-slot="metric-strip"]');
  await expect(metrics.getByText('Documents', { exact: true })).toBeVisible();
  await expect(metrics.getByText('Knowledge bases', { exact: true })).toBeVisible();
  await expect(metrics.getByText('Chunks', { exact: true })).toBeVisible();
  await expect(metrics.getByText('Retrievals', { exact: true })).toBeVisible();
});

test('the server with no API key says so', async ({ page }) => {
  await page.goto('/dashboard/overview');
  await expect(page.getByText('This server has no API key set')).toBeVisible();
});

test('a knowledge base can be created', async ({ page }) => {
  await page.goto('/dashboard/knowledge-bases');

  await expect(page.getByRole('heading', { name: 'Knowledge bases' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Handbook', exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'New knowledge base' }).click();
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Runbooks');
  await page.getByRole('button', { name: 'Create', exact: true }).click();

  await expect(page.getByText('Created “New”')).toBeVisible();
});

test('a knowledge base opens as a panel, and the URL carries it', async ({ page }) => {
  await page.goto('/dashboard/knowledge-bases');
  await page.getByRole('button', { name: 'Handbook', exact: true }).click();

  await expect(page.getByRole('heading', { name: 'Knowledge base' })).toBeVisible();
  // The URL is the state — a link to it opens the same panel.
  await expect(page).toHaveURL(new RegExp(`kb=${KB_HANDBOOK}`));
});

test('a deep link opens the same panel', async ({ page }) => {
  await page.goto(`/dashboard/knowledge-bases?kb=${KB_HANDBOOK}`);
  await expect(page.getByRole('heading', { name: 'Knowledge base' })).toBeVisible();
});

test('the document list shows what the corpus holds', async ({ page }) => {
  await page.goto('/dashboard/documents');

  await expect(page.getByRole('heading', { name: 'Documents' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'policy.pdf', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'retention.docx', exact: true })).toBeVisible();
  // A failed document says so. The badge appears in both the table
  // and the card list, so the assertion is on the first one rather
  // than on a single match.
  await expect(page.getByText('Failed', { exact: true }).first()).toBeVisible();
});

test('a document opens and shows its chunks', async ({ page }) => {
  await page.goto(`/dashboard/documents?doc=${DOC_POLICY}&tab=chunks`);

  await expect(page.getByRole('heading', { name: 'policy.pdf' })).toBeVisible();
  await expect(page.getByText('paragraph').first()).toBeVisible();
  await expect(page.getByText('table').first()).toBeVisible();
});

test('a document that was not retained says so', async ({ page }) => {
  await page.goto('/dashboard/documents');
  await page.getByRole('button', { name: 'retention.docx', exact: true }).click();

  await expect(page.getByText('Not retained', { exact: true })).toBeVisible();
});

test('a playground query returns results with their scores', async ({ page }) => {
  await page.goto('/dashboard/playground');

  await page.getByRole('textbox', { name: 'Query', exact: true }).fill('retention policy');
  await page.getByRole('button', { name: 'Search', exact: true }).click();

  await expect(page.getByText('2 results', { exact: false })).toBeVisible();
  // The score is the authoritative number. It is scoped to the
  // result list, because the raw JSON below shows it too.
  const results = page.getByRole('list', { name: '' }).last();
  await expect(results.getByText('0.0324', { exact: true })).toBeVisible();
  // The source is where the chunk came from.
  await expect(page.getByText(/doc-policy/).first()).toBeVisible();
  await expect(page.getByText(/p\. 3/).first()).toBeVisible();
});

test('the playground shows the raw response', async ({ page }) => {
  await page.goto('/dashboard/playground');
  await page.getByRole('textbox', { name: 'Query', exact: true }).fill('retention policy');
  await page.getByRole('button', { name: 'Search', exact: true }).click();

  await page.getByText('Raw response').click();
  await expect(page.getByText(/"score_type": "rrf"/)).toBeVisible();
});

test('an empty query is not sent to the server', async ({ page }) => {
  await page.goto('/dashboard/playground');
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toBeDisabled();
});

test('the observability view shows the request history', async ({ page }) => {
  await page.goto('/dashboard/observability');

  await expect(page.getByRole('heading', { name: 'Observability' })).toBeVisible();
  await expect(page.getByText('Vector search', { exact: true })).toBeVisible();
  await expect(page.getByText('Parse', { exact: true })).toBeVisible();
});

test('a request opens with its stage timeline', async ({ page }) => {
  await page.goto('/dashboard/observability');
  await page.getByText('Vector search', { exact: true }).first().click();

  await expect(page.getByRole('heading', { name: 'Request' })).toBeVisible();
  await expect(page.getByText('Timeline')).toBeVisible();
});

test('an unknown path is a 404 page, not the shell', async ({ page }) => {
  // The export ships its own not-found page. Serving the shell for an
  // address that does not exist would boot the application and let
  // the router discover the problem — which is a blank screen with a
  // spinner, not an answer.
  const response = await page.goto('/dashboard/nonexistent');

  expect(response?.status()).toBe(404);
  await expect(page.getByText('404', { exact: true }).first()).toBeVisible();
});

test('a delete confirmation opens from the row menu', async ({ page }) => {
  await page.goto('/dashboard/knowledge-bases');

  await page.getByRole('button', { name: 'Actions for Handbook' }).click();
  await page.getByRole('menuitem', { name: 'Delete' }).click();

  // The confirmation has to outlive the menu. A dialog rendered
  // inside the dropdown's tree is unmounted with it — the menu's exit
  // animation ends and takes the subtree, and the dialog with it.
  //
  // The wait is for the menu to leave the DOM, not to become hidden:
  // the dialog is in the tree while the menu is closing, and an
  // assertion that runs in that window passes on the bug.
  await expect(page.locator('[data-slot="dropdown-menu-content"]')).toHaveCount(0);
  await expect(page.getByRole('alertdialog')).toBeVisible();
  await expect(page.getByText('Delete Handbook?', { exact: true })).toBeVisible();

  // The delete needs the name typed back, so it cannot be fired by
  // accident.
  const confirm = page.getByRole('button', { name: 'Delete', exact: true });
  await expect(confirm).toBeDisabled();
  await page.getByLabel('Type the name to confirm').fill('Handbook');
  await expect(confirm).toBeEnabled();
});

test('a document delete confirmation opens from the row menu', async ({ page }) => {
  await page.goto('/dashboard/documents');

  await page.getByRole('button', { name: 'Actions for policy.pdf' }).click();
  await page.getByRole('menuitem', { name: 'Delete' }).click();

  // The menu is waited out first — see the test above.
  await expect(page.locator('[data-slot="dropdown-menu-content"]')).toHaveCount(0);
  await expect(page.getByRole('alertdialog')).toBeVisible();
  await expect(page.getByText('Delete policy.pdf?', { exact: true })).toBeVisible();
});

test('the sidebar navigates between the modules', async ({ page }) => {
  await page.goto('/dashboard/overview');

  await page.getByRole('link', { name: 'Documents' }).click();
  await expect(page).toHaveURL(/documents/);

  await page.getByRole('link', { name: 'Observability' }).click();
  await expect(page).toHaveURL(/observability/);
});

test('the command palette navigates', async ({ page }) => {
  await page.goto('/dashboard/overview');

  await page.keyboard.press('Meta+k');
  await page.getByPlaceholder(/Search pages/).fill('playground');
  await page.getByRole('option', { name: /Playground/ }).click();

  await expect(page).toHaveURL(/playground/);
});
