export type Scalar = string | number | boolean | null;
export type LinkTo = { label: string; href: string };
export type Post = { action: string; label: string; csrf: string; run_id?: string; seal?: boolean };
export type Cell = Scalar | LinkTo | Post | { badge: string } | { open: string; text: string } | { done: number; of: number } | { note: string };
export type TableData = { columns: { name: string; help: string }[]; rows: Cell[][]; keys?: (string | number)[] };
export type Day = { day: string; jobs: number; straight_through_rate: number | null };
export type FormField = {
  name: string;
  label: string;
  value: string;
  help: string;
  kind: 'text' | 'time' | 'choice' | 'suggest' | 'sql';
  choices?: string[];
  any?: boolean;
};

export type Block = {
  title?: string;
  text?: string;
  code?: string;
  live?: boolean;
  callout?: { label: string; icon?: 'warning' | 'check'; text?: string };
  error?: { message: string; detail?: string };
  link?: LinkTo & { newTab?: boolean };
  post?: Post | null;
  form?: { action: string; submit: string; clear?: boolean; fields: FormField[] };
  pager?: { links: { label: string; href: string | null }[]; note: string };
  tiles?: { name: string; value: string; detail: string }[];
  days?: Day[];
  table?: TableData;
  empty?: string;
  copy?: string;
  lists?: { title: string; items: (string | LinkTo)[] }[];
};
