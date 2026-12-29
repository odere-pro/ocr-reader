import type { APIRoute } from 'astro';
import { docGroups } from '../lib/content';
import { BASE, docPath } from '../lib/links';
import { entriesOf } from '../lib/search-index';

export const GET: APIRoute = async () => {
  const groups = await docGroups();
  const entries = groups.flatMap(({ label, docs }) =>
    docs.flatMap(({ file, title, description, tree }) =>
      entriesOf({ title, description, group: label, href: `${BASE}${docPath(file)}`, tree }),
    ),
  );
  return new Response(JSON.stringify(entries), { headers: { 'Content-Type': 'application/json' } });
};
