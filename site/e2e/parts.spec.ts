import { expect, test } from '@playwright/test';
import { PARTS, readData } from './site';

const CASE = readData('cases').find(({ state }) => state === 'fail');
const rowAddress = `#case-${CASE?.id ?? ''}`;

const nameOf = (text: string) => text.replace(/\s*#$/, '').trim();

test('LD-7 no part is current at the top of the page', async ({ page }) => {
  await page.goto('');
  const list = page.getByRole('navigation', { name: 'Parts', exact: true });
  await expect(list.locator('[aria-current]')).toHaveCount(0);
  await expect(page.getByText('Start', { exact: true })).toBeVisible();
  await expect(page.getByText(/^Part \d of \d$/)).toHaveCount(0);
});

test('one page holds each part in its order, with no link to a next part', async ({ page }) => {
  await page.goto('');
  const titles = (await page.getByRole('heading', { level: 2 }).allInnerTexts()).map(nameOf);
  expect(titles.filter((title) => /^\d\. /.test(title))).toHaveLength(PARTS.length);
  expect(titles).toContain('4. Documentation');
  expect(titles).toContain('5. FAQ');
  await expect(page.getByRole('link', { name: /^(Previous|Next)/ })).toHaveCount(0);
});

for (const [index, part] of PARTS.entries()) {
  test(`LD-5 LD-8 LD-9 the lists follow the scroll to ${part}`, async ({ page }) => {
    await page.goto('');
    const region = page.locator(`#part-${part}`);
    await region.evaluate((element) => {
      window.scrollTo(0, element.getBoundingClientRect().top + window.scrollY - 40);
    });
    const list = page.getByRole('navigation', { name: 'Parts', exact: true });
    await expect(page.getByText(`Part ${index + 1} of ${PARTS.length}`)).toBeVisible();
    await expect(list.locator('[aria-current]')).toHaveCount(1);
    const title = nameOf(await region.getByRole('heading', { level: 2 }).innerText());
    await expect(list.locator('[aria-current]')).toContainText(title.replace(/^\d\. /, ''));

    const titles = (
      await region.locator(':scope > section').getByRole('heading', { level: 3 }).allInnerTexts()
    )
      .map(nameOf)
      .filter((name) => /^\d\.\d+ /.test(name));
    const sections = page.getByRole('navigation', { name: /^In this part/ });
    await expect(sections).toHaveCount(1);
    expect(await sections.getByRole('link').allInnerTexts()).toEqual(titles);
    if (titles.length < 2) return;

    await page.setViewportSize({ width: 800, height: 900 });
    await expect(sections).toHaveCount(0);
    await region.getByText('On this page', { exact: true }).click();
    const menu = region.getByRole('navigation', { name: /^On this page/ });
    expect(await menu.getByRole('link').allInnerTexts()).toEqual(titles);
  });
}

test('LD-14 a closed column and a changed width stay after a reload', async ({ page }) => {
  await page.goto('');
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

  for (const path of ['', 'docs/cli/']) {
    test(`LD-15 LD-16 /${path} copies exactly the text of each block`, async ({ page }) => {
      await page.goto(path);
      const names = new Map<string, string>();
      for (const button of await page.locator('main button:has-text("Copy")').elementHandles()) {
        const [name, text] = await button.evaluate((node) => {
          const element = node as HTMLElement;
          return [
            element.textContent?.trim() ?? '',
            (element.querySelector('code') ?? element.parentElement?.querySelector('pre'))
              ?.textContent ?? '',
          ] as const;
        });
        await button.click();
        await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(text);
        expect(text).not.toMatch(/<[a-z][\w -]*>|…/i);
        expect(names.get(name) ?? text).toBe(text);
        names.set(name, text);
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
  await page.goto('');
  await page.getByRole('button', { name: /^Copy .*git clone/ }).click();
  await expect(page.getByRole('button', { name: /Select the text/ })).toBeVisible();
});

for (const [path, bar, table] of [
  ['', 'Show one group of commands', 'Commands of the project'],
  ['', 'Show the cases with one result or one reader', 'Test cases of the last run'],
  ['', 'Show the values with one verdict', 'Measured values of the last run'],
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
  await page.goto('');
  const questions = readData('questions');
  await page.getByRole('button', { name: 'You want to build with it' }).click();
  const shown = page.getByRole('list', { name: 'Questions' }).getByRole('heading', { level: 3 });
  await expect(shown).toHaveCount(questions.filter(({ reader }) => reader === 'build').length);
});

for (const [name, text] of [
  [CASE?.id ?? '', CASE?.file ?? ''],
  ['uv run ocr-reader dash', 'SQLite run store.'],
] as const) {
  test(`LD-20 a press on the row of "${name}" opens its note and closes it`, async ({ page }) => {
    await page.goto('');
    const row = page.getByRole('row', { name: new RegExp(`^(Copy )?${name}`) });
    const note = page.getByText(text, { exact: false }).first();
    await expect(note).toBeHidden();
    await row.getByRole('cell').first().click();
    await expect(note).toBeVisible();
    await row.focus();
    await page.keyboard.press('Escape');
    await expect(note).toBeHidden();
    await expect(row).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(note).toBeVisible();
    await page.getByRole('button', { name: `Close ${name}`, exact: false }).click();
    await expect(note).toBeHidden();
    await expect(row).toBeFocused();
  });
}

test.describe('a command in a row', () => {
  test.use({ permissions: ['clipboard-read', 'clipboard-write'] });

  test('is copied by a press and does not open the row', async ({ page }) => {
    await page.goto('');
    const row = page.locator('#command-ocr-reader-dash');
    await row.getByRole('button').click();
    await expect
      .poll(() => page.evaluate(() => navigator.clipboard.readText()))
      .toBe('uv run ocr-reader dash');
    await expect(page.getByText('SQLite run store.')).toBeHidden();
  });
});

for (const colorScheme of ['light', 'dark'] as const) {
  for (const name of ['Site', 'Sections']) {
    test(`the icon of the column ${name} is filled only while it is open, ${colorScheme}`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' });
      await page.goto('');
      const button = page.getByRole('button', { name, exact: true });
      const look = () =>
        button.evaluate((element) => ({
          button: getComputedStyle(element).backgroundColor,
          icon: getComputedStyle(element.querySelector('svg') ?? element).backgroundImage,
        }));
      const open = await look();
      expect(open.icon).toContain('gradient');
      await button.click();
      await page.mouse.move(700, 500);
      await expect.poll(look).toEqual({ button: open.button, icon: 'none' });
    });
  }
}

test('LD-21 the address of a row opens its note', async ({ page }) => {
  await page.goto(rowAddress);
  await expect(page.getByText(CASE?.file ?? '', { exact: true })).toBeInViewport();
});

test('LD-22 the large drawing opens, closes and gives the focus back', async ({ page }) => {
  await page.goto('');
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
