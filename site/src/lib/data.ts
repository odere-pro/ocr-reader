import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { z } from 'astro/zod';

const text = z.string().min(1);
const tone = z.enum(['pass', 'fail', 'neutral']);
const result = z.strictObject({
  name: text,
  value: text,
  number: z.number(),
  hits: z.number().nullable(),
  total: z.number().nullable(),
  goal: text,
  verdict: text,
  tone,
  requirement: text,
});
const option = z.strictObject({
  name: text,
  kind: z.enum(['option', 'argument']),
  required: z.boolean(),
  default: text.nullable(),
  what: z.string(),
});
const caseRow = z.strictObject({
  id: text,
  format: text,
  reader: z.enum(['code', 'model']),
  split: z.enum(['dev', 'test']),
  passed: z.number(),
  runs: z.number(),
  state: z.enum(['pass', 'mixed', 'fail']),
  file: text,
  expected: text,
});
const errorRow = z.strictObject({
  code: text,
  group: text,
  http: z.number(),
  exit: z.number(),
  retry: z.boolean(),
  todo: text,
});
const example = z.strictObject({
  id: text,
  title: text,
  call: text,
  status: z.number(),
  answer: text,
});
const reader = z.strictObject({
  id: text,
  role: text,
  text,
  links: z
    .array(z.strictObject({ label: text, to: text }))
    .min(2)
    .max(3),
});
const question = z.strictObject({
  id: z.string().regex(/^Q-\d+$/),
  reader: z.enum(['use', 'build', 'review']),
  question: text,
  answer: text,
  source: z.strictObject({ label: text, to: text }),
});
const keyRow = z.strictObject({ boxes: z.array(text).min(1), what: text, link: text, to: text });

export const SCHEMAS = {
  results: z.strictObject({
    run: z.strictObject({
      date: z.iso.date(),
      model: text,
      commit: text,
      cases: z.number(),
      held_out: z.number(),
      runs: z.number(),
      passed_all: z.number(),
      passed: z.boolean(),
    }),
    results: z.array(result).min(1),
  }),
  latency: z.strictObject({
    unit: text,
    target: z.number(),
    steps: z.array(z.strictObject({ name: text, value: z.number() })).min(1),
  }),
  cases: z.array(caseRow).min(1),
  commands: z
    .array(z.strictObject({ name: text, group: text, groupTitle: text, what: text }))
    .min(1),
  cli: z
    .array(z.strictObject({ name: text, call: text, what: text, options: z.array(option) }))
    .min(1),
  openapi: z
    .array(z.strictObject({ method: text, path: text, what: text, codes: z.array(text).min(1) }))
    .min(1),
  mcp: z.array(z.strictObject({ name: text, what: text, parameters: z.array(text) })).min(1),
  examples: z.array(example).min(1),
  limits: z.array(z.strictObject({ name: text, value: text })).min(1),
  errors: z.array(errorRow).min(1),
  site: z.strictObject({
    name: text,
    state: text,
    foot: text,
    title: text,
    lead: text,
    description: text,
    links: z.array(z.strictObject({ label: text, href: z.url() })),
    readers: z.array(reader).length(3),
  }),
  questions: z.array(question).min(1),
  diagrams: z.record(text, z.array(keyRow)),
};

type Name = keyof typeof SCHEMAS;
export type Data<N extends Name> = z.infer<(typeof SCHEMAS)[N]>;

const HAND_WRITTEN = new Set<Name>(['site', 'questions', 'diagrams']);
export const fileOf = (name: Name): string =>
  HAND_WRITTEN.has(name) ? `src/content/${name}.json` : `data/${name}.json`;

export function readData<N extends Name>(name: N, root = '.'): Data<N> {
  const file = fileOf(name);
  let content: unknown;
  try {
    content = JSON.parse(readFileSync(resolve(root, file), 'utf8'));
  } catch (error) {
    throw new Error(`site/${file} cannot be read: ${String(error)}`);
  }
  const read = SCHEMAS[name].safeParse(content);
  if (!read.success) throw new Error(`site/${file} is wrong: ${z.prettifyError(read.error)}`);
  return read.data as Data<N>;
}
