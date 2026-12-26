import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import Pager from './Pager.svelte';

describe('Pager', () => {
  it('links a page that exists and shows the other as text', () => {
    const pager = [
      { label: 'Newer', href: null },
      { label: 'Older', href: '/logs?text=a&before=3' },
    ];
    const { body } = render(Pager, { props: { pager, note: '2 event(s) on this page' } });
    expect(body).toMatch(/<a[^>]*href="\/logs\?text=a&amp;before=3"[^>]*>[^]*?Older/);
    expect(body).toMatch(/<span[^>]*>Newer<\/span>/);
    expect(body.match(/<a /g)).toHaveLength(1);
    expect(body).toContain('2 event(s) on this page');
  });

  it('shows nothing when there is nothing to tell', () => {
    expect(render(Pager, { props: { pager: [], note: '' } }).body).not.toContain('<nav');
  });
});
