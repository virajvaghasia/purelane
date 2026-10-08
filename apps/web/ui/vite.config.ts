import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

const backend = 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [svelte()],
  build: {
    // purelane-web serves this directory (apps/web/src/purelane_web/app.py).
    outDir: '../src/purelane_web/dist',
    emptyOutDir: true,
    assetsInlineLimit: 0,
  },
  server: { proxy: { '/api': backend, '/v1': backend } },
  resolve: process.env.VITEST ? { conditions: ['browser'] } : undefined,
  test: {
    environment: 'jsdom',
    include: ['tests/unit/**/*.test.ts'],
    coverage: {
      include: ['src/lib/**/*.{ts,svelte}'],
      exclude: ['src/lib/api/schema.d.ts'],
      thresholds: { lines: 80, branches: 75 },
    },
  },
});
