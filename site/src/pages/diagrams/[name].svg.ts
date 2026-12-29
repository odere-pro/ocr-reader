import type { APIRoute } from 'astro';
import { diagramNames, lightOf, readDiagram } from '../../lib/diagram';

const LIGHT = '.light';

export const getStaticPaths = () =>
  diagramNames().flatMap((name) => [{ params: { name } }, { params: { name: `${name}${LIGHT}` } }]);

export const GET: APIRoute = ({ params }) => {
  const name = params['name'] ?? '';
  const svg = name.endsWith(LIGHT)
    ? lightOf(readDiagram(name.slice(0, -LIGHT.length)))
    : readDiagram(name);
  return new Response(svg, { headers: { 'Content-Type': 'image/svg+xml' } });
};
