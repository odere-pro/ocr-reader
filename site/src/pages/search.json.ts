import { docGroups, siteParts } from '../lib/content';
import { readData } from '../lib/data';
import { entriesOf } from '../lib/search-index';

export const GET = async () => {
  const entries = entriesOf({
    parts: await siteParts(),
    docs: await docGroups(),
    commands: readData('commands'),
    cli: readData('cli'),
    questions: readData('questions'),
    cases: readData('cases'),
  });
  return new Response(JSON.stringify(entries), { headers: { 'Content-Type': 'application/json' } });
};
