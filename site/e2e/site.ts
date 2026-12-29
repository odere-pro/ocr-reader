import { globSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { readData } from '../src/lib/data';
import { PARTS } from '../src/lib/parts';

export { PARTS, readData };
export const WIDTHS = [1440, 1280, 800, 375, 320];
export const PAGES = globSync('**/index.html', { cwd: 'dist' })
  .map((file) => file.replace(/index\.html$/, ''))
  .sort();

export async function openSearch(page: Page) {
  await page.keyboard.press('ControlOrMeta+k');
  const field = page.getByRole('combobox', { name: 'Search the site' });
  await field.waitFor();
  await page.getByRole('option').first().waitFor();
  return field;
}
