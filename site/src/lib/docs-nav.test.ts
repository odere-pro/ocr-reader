import { globSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { GROUPS, groupDocs } from './docs-nav';

const doc = (file: string) => ({ file, title: file, description: 'x' });
const ALL = GROUPS.flatMap((group) => group.files);

describe('groupDocs', () => {
  it('puts each doc of the repo in one group', () => {
    const files = ['docs/*.md', 'docs/adr/*.md', 'docs/reviews/*.md'].flatMap((pattern) =>
      globSync(pattern, { cwd: '..' }),
    );
    const grouped = groupDocs(files.map(doc)).flatMap(({ docs }) => docs.map(({ file }) => file));
    expect(grouped.sort()).toEqual(files.sort());
  });

  it('puts the decision records in number order after their index', () => {
    const records = ['docs/adr/0002-b.md', 'docs/adr/0001-a.md', 'docs/adr/README.md'];
    const last = groupDocs([...ALL, ...records].map(doc)).at(-1);
    expect(last?.docs.map(({ file }) => file)).toEqual([
      'docs/adr/README.md',
      'docs/adr/0001-a.md',
      'docs/adr/0002-b.md',
    ]);
  });

  it('stops on a doc with no group and on a group with a missing doc', () => {
    expect(() => groupDocs([...ALL, 'docs/new.md'].map(doc))).toThrow('docs/new.md');
    expect(() => groupDocs(ALL.slice(1).map(doc))).toThrow(ALL[0]);
  });
});
