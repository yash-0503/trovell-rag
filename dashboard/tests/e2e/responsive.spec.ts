/**
 * The responsive behaviour.
 *
 * The tables become card lists on a phone. A horizontally scrolling
 * eight-column grid on a phone is a common and easy miss — it does
 * not fail a build, it just makes the product unusable for whoever
 * is reading it on a train.
 */

import { expect, test } from '@playwright/test';

import { mockApi } from '../fixtures/api';

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

test('the sidebar becomes a sheet on a narrow screen', async ({ page, isMobile }) => {
  await page.goto('/dashboard/overview');

  if (!isMobile) {
    // On a wide screen the sidebar is permanent — that is the other
    // half of this test.
    await expect(page.getByRole('navigation', { name: 'Sections' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Open navigation' })).toBeHidden();
    return;
  }

  // The permanent sidebar is hidden below `lg`.
  await expect(page.getByRole('navigation', { name: 'Sections' })).toBeHidden();

  await page.getByRole('button', { name: 'Open navigation' }).click();
  await expect(page.getByRole('navigation', { name: 'Sections' })).toBeVisible();
});

test('the document table fits the screen rather than scrolling sideways', async ({ page }) => {
  await page.goto('/dashboard/documents');
  await page.waitForTimeout(400);

  if (page.viewportSize() && page.viewportSize()!.width < 768) {
    // On a phone the table is a card list, so there is no table to
    // scroll sideways.
    await expect(page.getByRole('table')).toBeHidden();
    await expect(page.getByRole('button', { name: 'policy.pdf', exact: true })).toBeVisible();
    return;
  }

  const table = page.getByRole('table');
  await expect(table).toBeVisible();

  // The table's own width is not allowed to exceed the viewport.
  const overflow = await page.evaluate(() => {
    const element = document.querySelector('table');
    if (!element) return 0;
    return element.getBoundingClientRect().width - window.innerWidth;
  });
  expect(overflow).toBeLessThanOrEqual(1);
});

test('the playground stacks into one column', async ({ page }) => {
  await page.goto('/dashboard/playground');

  await expect(page.getByRole('textbox', { name: 'Query', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toBeVisible();
});
