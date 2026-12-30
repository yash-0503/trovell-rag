/**
 * Accessibility.
 *
 * The dashboard is a tool people use all day, often on a keyboard.
 * The checks here are the ones that catch the mistakes that matter:
 * a control with no name, a colour that carries meaning on its own,
 * a focus ring that is not visible.
 */

import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

import { mockApi } from '../fixtures/api';

const ROUTES = [
  '/dashboard/overview',
  '/dashboard/knowledge-bases',
  '/dashboard/documents',
  '/dashboard/playground',
  '/dashboard/observability',
  '/dashboard/configuration',
  '/dashboard/developers',
];

/**
 * Both themes.
 *
 * The palette is two sets of tokens, not one — the light theme is
 * paper and ink, the dark one is stage and a different muted — and a
 * colour that clears AA on one of them can fail on the other. A
 * single-theme pass is a pass over half the product.
 *
 * `defaultTheme="system"` with `enableSystem`, so emulating the
 * colour scheme is what selects the theme.
 */
const THEMES = ['light', 'dark'] as const;

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

for (const theme of THEMES) {
  for (const route of ROUTES) {
    test(`no obvious accessibility violations on ${route} in the ${theme} theme`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme: theme });
      await page.goto(route);
      await page.waitForTimeout(400);

      // The theme has to have actually taken. Without this the dark
      // test could run the light theme and pass — twice over the
      // same ground, which is exactly what it was doing before.
      const applied = await page.evaluate(() => document.documentElement.className);
      expect(applied, `${route} should be in the ${theme} theme`).toContain(theme);

      const results = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
        .analyze();

      const violations = results.violations.map((violation) => ({
        id: violation.id,
        impact: violation.impact,
        nodes: violation.nodes.length,
        help: violation.help,
      }));
      expect(violations).toEqual([]);
    });
  }
}

test('the theme toggle changes the theme', async ({ page }) => {
  await page.goto('/dashboard/overview');

  const html = page.locator('html');
  const before = await html.getAttribute('class');

  await page.getByRole('button', { name: /Switch to (light|dark) theme/ }).click();
  await page.waitForTimeout(200);

  const after = await html.getAttribute('class');
  expect(after).not.toBe(before);
});

test('the skip link is the first thing a keyboard reaches', async ({ page }) => {
  await page.goto('/dashboard/overview');

  await page.keyboard.press('Tab');
  const focused = await page.evaluate(() => document.activeElement?.textContent ?? '');
  expect(focused).toContain('Skip to content');
});

test('every icon-only button has a name', async ({ page }) => {
  await page.goto('/dashboard/documents');
  await page.waitForTimeout(300);

  const unnamed = await page.evaluate(() => {
    const buttons = Array.from(document.querySelectorAll('button'));
    return buttons
      .filter((button) => {
        const label = button.getAttribute('aria-label');
        const text = button.textContent?.trim();
        return !label && !text;
      })
      .map((button) => button.outerHTML.slice(0, 120));
  });
  expect(unnamed).toEqual([]);
});

test('the page has exactly one level-one heading', async ({ page }) => {
  await page.goto('/dashboard/overview');
  const h1s = await page.getByRole('heading', { level: 1 }).count();
  expect(h1s).toBe(1);
});
