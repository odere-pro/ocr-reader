import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';

const schema = z.strictObject({
  description: z.string().min(1),
  tags: z.array(z.string()).min(1),
  timestamp: z.coerce.date(),
});
const from = (base: string, pattern: string[]) =>
  defineCollection({ loader: glob({ base, pattern, generateId: ({ entry }) => entry }), schema });

export const collections = {
  docs: from('../docs', ['*.md', 'adr/*.md', 'reviews/*.md']),
  parts: from('./src/content/parts', ['*.md']),
};
