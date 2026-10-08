import { defineConfig, devices } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// The real app (rule scorer, red-team routes) on its own port, logging to a throwaway directory.
const data = mkdtempSync(join(tmpdir(), 'purelane-e2e-'));
const port = 8766;

export default defineConfig({
  testDir: 'tests/e2e',
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: { baseURL: `http://127.0.0.1:${port}`, trace: 'retain-on-failure' },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } },
    },
    { name: 'phone', use: { ...devices['Pixel 7'] } },
  ],
  webServer: {
    command: `uv run --package purelane-web --extra redteam purelane-web --redteam --port ${port}`,
    url: `http://127.0.0.1:${port}/healthz`,
    env: { PURELANE_WEB_DATA: data },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
