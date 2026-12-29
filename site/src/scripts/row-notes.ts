const NOTE = '[data-part="detail-row"]';

export function bindRowNotes(table: HTMLElement): void {
  const buttons = [...table.querySelectorAll<HTMLButtonElement>('button[data-row]')];
  const rowOf = (button: HTMLButtonElement) => button.closest('tr');
  const noteOf = (button: HTMLButtonElement) => {
    const next = rowOf(button)?.nextElementSibling;
    return next instanceof HTMLElement && next.matches(NOTE) ? next : null;
  };
  const isOpen = (button: HTMLButtonElement) => button.getAttribute('aria-expanded') === 'true';
  const setOpen = (button: HTMLButtonElement, open: boolean) => {
    button.setAttribute('aria-expanded', String(open));
    noteOf(button)?.toggleAttribute('data-open', open);
  };
  const show = (shown: HTMLButtonElement | undefined) => {
    for (const button of buttons) setOpen(button, button === shown);
  };
  const ownerOf = (target: EventTarget | null) =>
    target instanceof Element
      ? buttons.find((button) => button.contains(target) || noteOf(button)?.contains(target))
      : undefined;
  const close = (button: HTMLButtonElement) => {
    setOpen(button, false);
    button.focus();
  };
  const showAddress = () => {
    const id = decodeURIComponent(location.hash.slice(1));
    const found = buttons.find((button) => id !== '' && rowOf(button)?.id === id);
    if (found !== undefined) show(found);
  };

  table.addEventListener('click', ({ target }) => {
    const button = ownerOf(target);
    if (button === undefined || !(target instanceof Element)) return;
    if (button.contains(target)) show(isOpen(button) ? undefined : button);
    else if (target.closest('[data-value="dismiss"]')) close(button);
  });
  table.addEventListener('keydown', (event) => {
    const button = event.key === 'Escape' ? ownerOf(event.target) : undefined;
    if (button === undefined || !isOpen(button)) return;
    event.preventDefault();
    close(button);
  });
  new MutationObserver(() => {
    for (const button of buttons)
      if (isOpen(button) && rowOf(button)?.hidden) setOpen(button, false);
  }).observe(table, { attributeFilter: ['hidden'], subtree: true });
  window.addEventListener('hashchange', showAddress);
  showAddress();
}
