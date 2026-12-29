export function bindEscape(body: HTMLElement): void {
  body.addEventListener('keydown', ({ key, target }) => {
    if (key !== 'Escape' || !(target instanceof HTMLElement)) return;
    const row = target.closest<HTMLElement>('tr');
    const note = row?.nextElementSibling;
    if (!row || !(note instanceof HTMLElement) || !note.hasAttribute('data-open')) return;
    row.click();
    row.focus();
  });
}
