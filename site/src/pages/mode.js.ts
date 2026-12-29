import { mode } from '@odere-pro/ui-components-kit-core';

export const GET = () =>
  new Response(mode.prePaint, { headers: { 'Content-Type': 'text/javascript' } });
