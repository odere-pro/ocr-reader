import { defineConfig } from 'astro/config';

export default defineConfig({
  site: 'https://odere-pro.github.io',
  base: '/ocr-reader',
  output: 'static',
  trailingSlash: 'always',
  build: { inlineStylesheets: 'never' },
  devToolbar: { enabled: false },
  vite: { build: { assetsInlineLimit: 0 }, server: { fs: { allow: ['..'] } } },
});
