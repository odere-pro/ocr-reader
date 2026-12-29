export function bindSideList(list: HTMLElement, detail: HTMLElement): void {
  const items = [...list.querySelectorAll<HTMLElement>('li')];
  const start = detail.textContent ?? '';
  const update = () => {
    const index = items.findIndex((item) => item.querySelector('[aria-current]') !== null);
    detail.textContent = index < 0 ? start : `Part ${index + 1} of ${items.length}`;
    list.scrollTo({ left: items[Math.max(0, index)]?.offsetLeft ?? 0 });
  };
  new MutationObserver(update).observe(list, { attributeFilter: ['aria-current'], subtree: true });
  update();
}
