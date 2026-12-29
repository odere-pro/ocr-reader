import { searchWindow } from '@odere-pro/ui-components-kit-core';
import { find, type Entry } from '../lib/search';

let index: Promise<Entry[]> | undefined;

async function load(address: string): Promise<Entry[]> {
  const answer = await fetch(address);
  if (!answer.ok) throw new Error(String(answer.status));
  return (await answer.json()) as Entry[];
}

export function bindSearch(root: HTMLElement): void {
  const { index: address = '', error = '' } = root.dataset;
  root.addEventListener('searchText', (event) => {
    const { text, filter } = (event as CustomEvent<{ text: string; filter: string }>).detail;
    index ??= load(address);
    index.then(
      (entries) => {
        const pressed = root.querySelector<HTMLElement>('[role="toolbar"] [aria-pressed="true"]');
        if ((pressed?.dataset['value'] ?? '') === filter)
          searchWindow.showResults(root, find(entries, text, filter), text);
      },
      () => {
        index = undefined;
        searchWindow.showMessage(root, error);
      },
    );
  });
}
