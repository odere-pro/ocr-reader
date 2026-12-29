import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { openSearch, PARTS, readData } from './site';

const titleOf = (part: string): string =>
  /^# (.+)$/m.exec(readFileSync(`src/content/parts/${part}.md`, 'utf8'))?.[1] ?? '';

test('LD-10 the keys and the button open the search, and Escape gives the focus back', async ({
  page,
}) => {
  await page.goto('idea/');
  const button = page.getByRole('button', { name: /^Search/ });
  await button.click();
  await expect(page.getByRole('combobox', { name: 'Search the site' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(button).toBeFocused();
  await expect(await openSearch(page)).toBeFocused();
  await expect(page.getByRole('option').first()).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

const [question] = readData('questions');
for (const [query, address] of [
  ...PARTS.map((part) => [titleOf(part), `${part}/`] as const),
  ['make check', 'reference/#command-make-check'],
  ['ocr-reader parse', 'reference/#command-ocr-reader-parse'],
  [question?.id ?? '', `questions/#${question?.id.toLowerCase() ?? ''}`],
] as const) {
  test(`LD-11 a search for "${query}" gives that item first`, async ({ page, baseURL }) => {
    await page.goto('');
    const field = await openSearch(page);
    await field.fill(query);
    await expect(page.getByRole('option').first()).toContainText(query);
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(`${baseURL ?? ''}${address}`);
  });
}

test('LD-12 the search works while the left column is closed', async ({ page }) => {
  await page.goto('run/');
  await page.getByRole('button', { name: 'Site' }).click();
  await expect(page.getByRole('complementary', { name: 'Site' })).toBeHidden();
  const button = page.getByRole('button', { name: /^Search/ });
  await expect(button).toBeVisible();
  await expect(page.getByRole('link', { name: 'ocr-reader', exact: true })).toBeVisible();
  await button.click();
  await expect(page.getByRole('combobox', { name: 'Search the site' })).toBeFocused();
  await page.keyboard.press('Escape');
  await openSearch(page);
});

test('LD-13 a result for a hidden row shows the row', async ({ page }) => {
  await page.goto('reference/');
  await page.getByRole('button', { name: /^lint \d/ }).click();
  const row = page.getByRole('row', { name: /make dev setup/ });
  await expect(row).toBeHidden();
  const field = await openSearch(page);
  await field.fill('make dev setup');
  await expect(page.getByRole('option').first()).toContainText('make dev setup');
  await page.keyboard.press('Enter');
  await expect(row).toBeVisible();
  await expect(row).toBeInViewport();
});

test('a search with no result says what to try', async ({ page }) => {
  await page.goto('');
  const field = await openSearch(page);
  await field.fill('zzzz');
  await expect(page.getByText(/^Nothing matches\. Try/).first()).toBeVisible();
});

test('the search says so when its index does not load', async ({ page }) => {
  await page.route('**/search.json', (route) => route.abort());
  await page.goto('');
  await page.keyboard.press('ControlOrMeta+k');
  await expect(page.getByText(/^The search did not load/).first()).toBeVisible();
});
