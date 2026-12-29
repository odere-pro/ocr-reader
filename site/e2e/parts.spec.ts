import { expect, test } from '@playwright/test';
import { PARTS, readData } from './site';

const CASE = readData('cases').find(({ state }) => state === 'fail');
const rowAddress = `data/#case-${CASE?.id ?? ''}`;

test('LD-7 no part is current on the home page', async ({ page }) => {
  await page.goto('');
  const list = page.getByRole('navigation', { name: 'Parts', exact: true });
  await expect(list.locator('[aria-current]')).toHaveText('Start');
  await expect(page.getByText(/^Part \d of \d$/)).toHaveCount(0);
});

for (const [index, part] of PARTS.entries()) {
  test(`LD-5 LD-8 LD-9 the lists of ${part} name its place and its sections`, async ({ page }) => {
    await page.goto(`${part}/`);
    const list = page.getByRole('navigation', { name: 'Parts', exact: true });
    await expect(list.locator('[aria-current]')).toHaveCount(1);
    await expect(list.locator('[aria-current]')).toContainText(`${index + 1}. `);
    await expect(page.getByText(`Part ${index + 1} of ${PARTS.length}`)).toBeVisible();

    const titles = (await page.getByRole('heading', { level: 2 }).allInnerTexts()).map((title) =>
      title.replace(/\s*#$/, '').trim(),
    );
    if (titles.length < 2) return;
    const sections = page.getByRole('navigation', { name: 'In this part' });
    expect(await sections.getByRole('link').allInnerTexts()).toEqual(titles);

    await page.setViewportSize({ width: 800, height: 900 });
    await expect(sections).toBeHidden();
    await page.getByText('On this page', { exact: true }).click();
    const menu = page.getByRole('navigation', { name: /^On this page/ });
    expect(await menu.getByRole('link').allInnerTexts()).toEqual(titles);
  });
}

test('LD-14 a closed column and a changed width stay after a reload', async ({ page }) => {
  await page.goto('idea/');
  const side = page.getByRole('complementary', { name: 'Site' });
  const start = (await side.boundingBox())?.width ?? 0;
  await page.getByRole('separator', { name: 'Site' }).focus();
  await page.keyboard.press('End');
  const wide = (await side.boundingBox())?.width ?? 0;
  expect(wide).toBeGreaterThan(start);
  await page.getByRole('button', { name: 'Sections' }).click();
  await page.addInitScript(() => {
    const shifts: number[] = [];
    Object.assign(window, { shifts });
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries())
        shifts.push((entry as unknown as { value: number }).value);
    }).observe({ type: 'layout-shift', buffered: true });
  });
  await page.reload();
  await page.waitForLoadState('networkidle');
  expect((await side.boundingBox())?.width).toBe(wide);
  await expect(page.getByRole('complementary', { name: 'Sections' })).toBeHidden();
  const shifts = await page.evaluate(() => (window as unknown as { shifts: number[] }).shifts);
  expect(shifts.reduce((sum, value) => sum + value, 0)).toBeLessThan(0.01);
});

test.describe('copy', () => {
  test.use({ permissions: ['clipboard-read', 'clipboard-write'] });

  for (const path of ['run/', 'reference/', 'docs/cli/']) {
    test(`LD-15 LD-16 /${path} copies exactly the text of each block`, async ({ page }) => {
      await page.goto(path);
      const names = new Map<string, string>();
      for (const button of await page.getByRole('button', { name: /^Copy / }).all()) {
        const name = (await button.innerText()) + ((await button.textContent()) ?? '');
        const block = button.locator('xpath=following-sibling::pre');
        const text =
          (await block.count()) > 0
            ? await block.textContent()
            : await button.locator('code').textContent();
        await button.click();
        await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(text);
        expect(text).not.toMatch(/<[a-z][\w -]*>|…/i);
        expect(names.get(name) ?? text).toBe(text);
        names.set(name, text ?? '');
        if (names.size > 14) break;
      }
      expect(names.size).toBeGreaterThan(0);
    });
  }
});

test('LD-17 the button says so when the browser refuses a copy', async ({ page }) => {
  await page.addInitScript(() => {
    navigator.clipboard.writeText = () => Promise.reject(new Error('refused'));
  });
  await page.goto('run/');
  await page.getByRole('button', { name: /^Copy .*git clone/ }).click();
  await expect(page.getByRole('button', { name: /Select the text/ })).toBeVisible();
});

for (const [path, bar, table] of [
  ['reference/', 'Show one group of commands', 'Commands of the project'],
  ['data/', 'Show the cases with one result or one reader', 'Test cases of the last run'],
  ['data/', 'Show the values with one verdict', 'Measured values of the last run'],
] as const) {
  test(`LD-19 each chip of "${table}" shows its rows and their count`, async ({ page }) => {
    await page.goto(path);
    const chips = page.getByRole('group', { name: bar }).getByRole('button');
    const rows = page.getByRole('table', { name: table }).locator('tbody tr[data-values]:visible');
    const all = await rows.count();
    let sum = 0;
    for (const chip of (await chips.all()).slice(1)) {
      await chip.click();
      await expect(chip).toHaveAttribute('aria-pressed', 'true');
      const shown = await rows.count();
      const [, given] = /(\d+)$/.exec(await chip.innerText()) ?? [];
      if (given !== undefined) expect(shown).toBe(Number(given));
      await expect(page.getByText(`${shown} of ${all} rows in ${table}`)).toBeVisible();
      sum += shown;
    }
    expect(sum).toBeGreaterThanOrEqual(all);
  });
}

test('LD-19 each chip of the questions shows the questions of its reader', async ({ page }) => {
  await page.goto('questions/');
  const questions = readData('questions');
  await page.getByRole('button', { name: 'You want to build with it' }).click();
  const shown = page.getByRole('list', { name: 'Questions' }).getByRole('heading', { level: 3 });
  await expect(shown).toHaveCount(questions.filter(({ reader }) => reader === 'build').length);
});

test('LD-20 the note of a row opens, closes and gives the focus back', async ({ page }) => {
  await page.goto('data/');
  const button = page.getByRole('button', { name: CASE?.id ?? '', exact: true });
  const file = page.getByText(CASE?.file ?? '', { exact: true });
  await expect(file).toBeHidden();
  await button.click();
  await expect(file).toBeVisible();
  await expect(button).toHaveAttribute('aria-expanded', 'true');
  await page.keyboard.press('Escape');
  await expect(file).toBeHidden();
  await expect(button).toBeFocused();

  await button.click();
  await page.getByRole('button', { name: `Close ${CASE?.id ?? ''}` }).click();
  await expect(file).toBeHidden();
  await expect(button).toBeFocused();

  await button.click();
  await page.getByRole('button', { name: /^Passes \d/ }).click();
  await expect(file).toBeHidden();
  await page.getByRole('button', { name: /^All \d/ }).click();
  await expect(file).toBeHidden();
  await expect(button).toHaveAttribute('aria-expanded', 'false');
});

test('LD-21 the address of a row opens its note', async ({ page }) => {
  await page.goto(rowAddress);
  await expect(page.getByText(CASE?.file ?? '', { exact: true })).toBeInViewport();
});

test('LD-22 the large drawing opens, closes and gives the focus back', async ({ page }) => {
  await page.goto('architecture/');
  const open = page.getByRole('button', { name: 'Open large' }).first();
  await open.click();
  await expect(page.getByRole('dialog').getByRole('img')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Close the drawing' })).toBeFocused();
  const twice = await page.evaluate(() => {
    const ids = [...document.querySelectorAll('[id]')].map(({ id }) => id);
    return ids.filter((id, index) => ids.indexOf(id) !== index);
  });
  expect(twice).toEqual([]);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(open).toBeFocused();
});
