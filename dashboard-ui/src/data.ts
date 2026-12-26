export type Loaded = { data: unknown } | { error: string };

const MESSAGES: Record<number, string> = {
  404: 'There is no such run. Open Runs to see each run.',
  503: 'The run database cannot be read. Run a job first.',
};

export const load = async (path: string): Promise<Loaded> => {
  try {
    const reply = await fetch(path, { headers: { Accept: 'application/json' } });
    if (reply.ok) return { data: await reply.json() };
    return { error: MESSAGES[reply.status] ?? `The server answered ${reply.status}.` };
  } catch {
    return { error: 'The dashboard server does not answer. Start it again, then load this page.' };
  }
};
