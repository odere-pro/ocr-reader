export const KINDS = ['part', 'section', 'command', 'question', 'case', 'document'] as const;
export type Kind = (typeof KINDS)[number];
export type Entry = { kind: Kind; label: string; context: string; href: string; text: string };
export type Found = {
  label: string;
  items: { label: string; context: string; href: string; icon: string; filter: Kind }[];
};

export const GROUPS: Record<Kind, { label: string; icon: string }> = {
  part: { label: 'Parts', icon: 'book_open' },
  section: { label: 'Sections', icon: 'text_bullet_list_ltr' },
  command: { label: 'Commands', icon: 'window_console' },
  question: { label: 'Questions', icon: 'question_circle' },
  case: { label: 'Test cases', icon: 'database' },
  document: { label: 'Documents', icon: 'document' },
};

const SAME = 32;
const START = 8;
const NAME = 4;
const CONTEXT = 2;

export const fold = (text: string): string =>
  text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();

function scoreOf(entry: Entry, query: string, words: readonly string[]): number {
  const label = fold(entry.label);
  const context = fold(entry.context);
  const text = fold(entry.text);
  const scores = words.map((word): number => {
    if (label.startsWith(word)) return START;
    if (label.includes(word)) return NAME;
    if (context.includes(word)) return CONTEXT;
    return text.includes(word) ? 1 : 0;
  });
  if (scores.includes(0)) return 0;
  const same = label === query || label.startsWith(`${query}:`);
  return scores.reduce((sum, score) => sum + score, same ? SAME * words.length : 0);
}

export function find(entries: readonly Entry[], query: string, filter = '', limit = 8): Found[] {
  const text = fold(query);
  const words = text.split(' ').filter(Boolean);
  const isStart = ({ kind }: Entry) => kind === 'part' || kind === 'section';
  const scored = entries
    .filter(({ kind }) => filter === '' || kind === filter)
    .map((entry) => ({
      entry,
      score:
        words.length > 0 ? scoreOf(entry, text, words) : Number(filter !== '' || isStart(entry)),
    }))
    .filter(({ score }) => score > 0)
    .sort((a, b) => b.score - a.score);
  const most = words.length === 0 || filter !== '' ? entries.length : limit;
  return KINDS.map((kind) => scored.filter(({ entry }) => entry.kind === kind))
    .filter((rows) => rows.length > 0)
    .sort((a, b) => (b[0]?.score ?? 0) - (a[0]?.score ?? 0))
    .map((rows) => {
      const { label, icon } = GROUPS[rows[0]?.entry.kind ?? 'part'];
      const items = rows.slice(0, most).map(({ entry }) => ({
        label: entry.label,
        context: entry.context,
        href: entry.href,
        icon,
        filter: entry.kind,
      }));
      return { label, items };
    });
}
