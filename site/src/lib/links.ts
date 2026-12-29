import { posix } from 'node:path';

export type Kind = 'file' | 'dir' | null;

export const BASE = '/ocr-reader/';
export const REPO = 'https://github.com/odere-pro/ocr-reader';

export const PART_FOLDER = 'site/src/content/parts';

export const partId = (name: string): string => `part-${name}`;
export const partUrl = (name: string, anchor = partId(name)): string => `${BASE}#${anchor}`;

export const docPath = (file: string): string =>
  `${file
    .replace(/(?:README)?\.md$/, '')
    .replace(/\/$/, '')
    .toLowerCase()}/`;

export const fileUrl = (path: string, kind: Kind = 'file'): string =>
  `${REPO}/${kind === 'dir' ? 'tree' : 'blob'}/main/${path}`;

const isDoc = (path: string): boolean => path.startsWith('docs/') && path.endsWith('.md');
const isPart = (path: string): boolean => posix.dirname(path) === PART_FOLDER;
const isDiagram = (path: string): boolean => /^docs\/diagrams\/[\w-]+\.svg$/.test(path);

export function linksOf(from: string, kindOf: (path: string) => Kind): (address: string) => string {
  return (address) => {
    const [target = '', anchor] = address.split('#');
    const path = posix.join(posix.dirname(from), target).replace(/\/$/, '');
    const kind = path.startsWith('..') ? null : kindOf(path);
    if (kind === null) throw new Error(`${from} links to a missing file: ${address}`);
    const hash = anchor === undefined ? '' : `#${anchor}`;
    if (isDoc(path)) return `${BASE}${docPath(path)}${hash}`;
    if (isPart(path)) return partUrl(posix.basename(path, '.md'), anchor);
    if (isDiagram(path)) return `${BASE}${path.replace('docs/', '')}`;
    return `${fileUrl(path, kind)}${hash}`;
  };
}
