import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  base: '/static/',
  plugins: [svelte()],
  build: {
    outDir: process.env.UI_OUT ?? '../src/adapters/dashboard/static',
    emptyOutDir: true,
    assetsInlineLimit: 0,
    cssCodeSplit: false,
    modulePreload: false,
    rollupOptions: {
      output: { entryFileNames: 'app.js', assetFileNames: '[name][extname]', codeSplitting: false },
    },
  },
  test: { include: ['src/**/*.test.ts'], server: { deps: { inline: [/ui-components-kit/] } } },
});
