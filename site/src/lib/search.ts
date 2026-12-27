export type Entry = { label: string; context: string; href: string; text: string; page: boolean };
export type Found = { label: string; items: { label: string; context: string; href: string }[] };

const NAME_WEIGHT = 4;
const CONTEXT_WEIGHT = 2;

export const fold = (text: string): string =>
  text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();

function scoreOf(entry: Entry, words: readonly string[]): number {
  const [label, context, text] = [entry.label, entry.context, entry.text].map(fold) as [
    string,
    string,
    string,
  ];
  const scores = words.map((word): number => {
    if (label.includes(word)) return NAME_WEIGHT;
    if (context.includes(word)) return CONTEXT_WEIGHT;
    return text.includes(word) ? 1 : 0;
  });
  return scores.includes(0) ? 0 : scores.reduce((sum, score) => sum + score, 0);
}

export function find(entries: readonly Entry[], query: string, limit = 12): Found[] {
  const words = fold(query).split(' ').filter(Boolean);
  const scored = entries
    .map((entry) => ({
      entry,
      score: words.length === 0 ? Number(entry.page) : scoreOf(entry, words),
    }))
    .filter(({ score }) => score > 0)
    .sort((a, b) => b.score - a.score);
  const group = (label: string, page: boolean, most: number): Found => ({
    label,
    items: scored
      .filter(({ entry }) => entry.page === page)
      .slice(0, most)
      .map(({ entry: { label: name, context, href } }) => ({ label: name, context, href })),
  });
  const pages = group('Pages', true, words.length === 0 ? entries.length : limit);
  return [pages, group('Sections', false, limit)].filter(({ items }) => items.length > 0);
}
