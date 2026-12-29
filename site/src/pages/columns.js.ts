import { sideColumns } from '@odere-pro/ui-components-kit-core';

export const GET = () =>
  new Response(sideColumns.prePaint, { headers: { 'Content-Type': 'text/javascript' } });
