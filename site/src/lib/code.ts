export type Piece = { text: string; kind?: 'option' | 'name' | 'string' | 'comment' };
type Kind = NonNullable<Piece['kind']>;

const STRING = /"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'/;
const HASH = /(?<=^|\s)#[^\n]*/;
const words = (list: string) => new RegExp(`\\b(?:${list})\\b`);
const RULES: Record<string, [Kind, RegExp][]> = {
  bash: [
    ['comment', HASH],
    ['string', STRING],
    ['option', /(?<=\s)--?[A-Za-z][\w-]*/],
    ['name', /(?<=^|\n|&& |\| )[\w./-]+/],
  ],
  python: [
    ['comment', HASH],
    ['string', STRING],
    ['name', words('from|import|def|class|return|if|else|for|in|with|as|print|None|True|False')],
    ['option', /\b[a-z_]+(?==)/],
  ],
  json: [
    ['name', /"(?:[^"\\\n]|\\.)*"(?=\s*:)/],
    ['string', STRING],
    ['option', /\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?\b/],
  ],
  toml: [
    ['comment', HASH],
    ['name', /(?<=^|\n)\[+[^\]\n]+\]+/],
    ['string', STRING],
    ['option', /(?<=^|\n)[\w.-]+(?=\s*=)/],
  ],
};
const SAME: Record<string, string> = { sh: 'bash', shell: 'bash', console: 'bash', py: 'python' };

export const PLACEHOLDER = /<[a-z][\w .-]*>|…|\.\.\./i;

export function colour(code: string, language: string): Piece[] {
  const rules = RULES[SAME[language] ?? language];
  if (rules === undefined) return [{ text: code }];
  const pattern = new RegExp(rules.map(([, { source }]) => `(${source})`).join('|'), 'g');
  const pieces: Piece[] = [];
  let end = 0;
  for (const match of code.matchAll(pattern)) {
    const rule = rules[match.slice(1).findIndex((group) => group !== undefined)];
    if (rule === undefined || match[0] === '') continue;
    if (match.index > end) pieces.push({ text: code.slice(end, match.index) });
    pieces.push({ text: match[0], kind: rule[0] });
    end = match.index + match[0].length;
  }
  if (end < code.length) pieces.push({ text: code.slice(end) });
  return pieces;
}
