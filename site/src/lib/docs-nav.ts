export type Doc = { file: string; title: string; description: string };

const ADR = 'docs/adr/';
const ADR_INDEX = `${ADR}README.md`;
const group = (label: string, ...names: string[]) => ({
  label,
  files: names.map((name) => `docs/${name}.md`),
});

export const GROUPS = [
  group('Use it', 'cli', 'interfaces', 'errors', 'models', 'configuration'),
  group('Understand it', 'architecture', 'system-design', 'patterns', 'glossary'),
  group('Trust it', 'security', 'limits', 'requirements', 'model-builds', 'reviews/eval-quality'),
  group(
    'Run and develop it',
    'servers',
    'container',
    'budget-buddy',
    'dx',
    'make-targets',
    'STYLE',
  ),
];

export function groupDocs<T extends Doc>(docs: readonly T[]): { label: string; docs: T[] }[] {
  const byFile = new Map(docs.map((doc) => [doc.file, doc]));
  const known = new Set(GROUPS.flatMap(({ files }) => files));
  const lost = docs.find(({ file }) => !known.has(file) && !file.startsWith(ADR));
  if (lost !== undefined) throw new Error(`docs-nav.ts has no group for ${lost.file}`);
  const pick = (file: string): T => {
    const doc = byFile.get(file);
    if (doc === undefined) throw new Error(`docs-nav.ts names a missing doc: ${file}`);
    return doc;
  };
  const records = docs
    .filter(({ file }) => file.startsWith(ADR) && file !== ADR_INDEX)
    .sort((a, b) => a.file.localeCompare(b.file));
  return [
    ...GROUPS.map(({ label, files }) => ({ label, docs: files.map(pick) })),
    { label: 'Decisions', docs: [...docs.filter(({ file }) => file === ADR_INDEX), ...records] },
  ];
}
