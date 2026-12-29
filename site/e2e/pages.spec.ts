import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { PAGES, WIDTHS } from './site';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];

for (const path of PAGES) {
  test(`LD-2 LD-3 LD-33 LD-37 LD-39 /${path} is accessible, fits and asks no other host`, async ({
    page,
    baseURL,
  }) => {
    const problems: string[] = [];
    page.on('console', (message) => {
      if (message.type() === 'error') problems.push(message.text());
    });
    page.on('pageerror', (error) => problems.push(error.message));
    page.on('request', (request) => {
      if (!request.url().startsWith(baseURL ?? '')) problems.push(request.url());
    });
    await page.goto(path);
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' });
      const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      for (const { id, impact, nodes } of violations)
        if (impact === 'serious' || impact === 'critical' || id === 'target-size')
          problems.push(`${colorScheme} ${id}: ${nodes[0]?.html.slice(0, 200) ?? ''}`);
    }
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: 812 });
      const [scroll, client] = await page.evaluate(() => {
        const { scrollWidth, clientWidth } = document.documentElement;
        return [scrollWidth, clientWidth] as const;
      });
      if (scroll > client) problems.push(`${width}: ${scroll} is wider than ${client}`);
    }
    if (path.startsWith('docs/') && path !== 'docs/') {
      await expect(page.getByRole('button', { name: /^Search/ })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Dark mode' })).toBeVisible();
      await expect(page.getByText(/^Built from commit/)).toBeVisible();
      await expect(page.getByRole('link', { name: 'ocr-reader', exact: true })).toBeVisible();
    }
    expect(problems).toEqual([]);
  });
}

for (const path of ['', 'docs/', 'docs/cli/']) {
  test(`LD-4 /${path} starts with the skip link`, async ({ page }) => {
    await page.goto(path);
    await page.keyboard.press('Tab');
    const link = page.getByRole('link', { name: 'Skip to the content' });
    await expect(link).toBeFocused();
    await expect(link).toBeInViewport();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('main')).toBeFocused();
  });
}

test('LD-31 the chosen mode stays and shows first on another page', async ({ page }) => {
  await page.goto('');
  const button = page.getByRole('button', { name: 'Dark mode' });
  await expect(button).toHaveAttribute('aria-pressed', 'false');
  await button.click();
  await expect(button).toHaveAttribute('aria-pressed', 'true');
  for (const path of ['', 'docs/', 'docs/errors/']) {
    await page.goto(path, { waitUntil: 'commit' });
    await page.waitForSelector('body', { state: 'attached' });
    expect(await page.evaluate(() => document.documentElement.dataset['mode'])).toBe('dark');
  }
});

test.describe('with no script', () => {
  test.use({ javaScriptEnabled: false });

  for (const path of ['', 'docs/', 'docs/cli/']) {
    test(`LD-32 /${path} shows its text and no dead control`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await expect(page.getByRole('button')).toHaveCount(0);
      for (const table of await page.getByRole('table').all()) await expect(table).toBeVisible();
    });
  }

  test('LD-32 the notes of the rows and the drawings show', async ({ page }) => {
    await page.goto('');
    await expect(page.getByText('tests/corpus/photo_800px.jpg')).toBeVisible();
    await expect(page.getByRole('img', { name: /Path of one file/ })).toBeVisible();
  });
});

for (const path of ['', 'docs/system-design/']) {
  test(`LD-35 /${path} prints with no control and no cut drawing`, async ({ page }) => {
    await page.goto(path);
    await page.setViewportSize({ width: 718, height: 1000 });
    await page.emulateMedia({ media: 'print' });
    const controls = page.getByRole('button').filter({ hasNot: page.locator('code') });
    await expect(controls).toHaveCount(0);
    await expect(page.getByRole('complementary')).toHaveCount(0);
    const cut = await page.evaluate(
      () =>
        [...document.querySelectorAll('figure svg')].filter(
          (drawing) => drawing.getBoundingClientRect().right > document.documentElement.clientWidth,
        ).length,
    );
    expect(cut).toBe(0);
  });
}

for (const [path, current] of [
  ['', 'Idea and results'],
  ['#part-architecture', 'Architecture'],
  ['#know-the-limits', 'Privacy and limits'],
  ['docs/cli/', 'CLI, dashboard'],
] as const) {
  for (const width of [375, 320]) {
    test(`LD-6 LD-38 /${path} has a low top bar with the current place at ${width}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 812 });
      await page.goto(path);
      const bar = page.getByRole('complementary', { name: 'Site' });
      expect((await bar.boundingBox())?.height).toBeLessThanOrEqual(120);
      await expect(bar.getByText(current).first()).toBeInViewport({ ratio: 0.4 });
      await expect(bar.getByRole('button', { name: /^Search/ })).toBeInViewport();
    });
  }
}

for (const path of ['', 'docs/cli/', 'docs/limits/']) {
  for (const height of [900, 600]) {
    test(`/${path} keeps the links and the mode button at the bottom at ${height}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: 1440, height });
      await page.goto(path);
      const button = page.getByRole('button', { name: 'Dark mode' });
      await expect(button).toBeInViewport({ ratio: 1 });
      await expect(page.getByRole('link', { name: /^LinkedIn/ })).toBeInViewport({ ratio: 1 });
      await expect(page.getByRole('link', { name: /^GitHub/ })).toBeInViewport({ ratio: 1 });
      const box = await button.boundingBox();
      expect(height - (box?.y ?? 0) - (box?.height ?? 0)).toBeLessThanOrEqual(40);
      expect(box?.width).toBeLessThanOrEqual(40);
    });
  }
}
