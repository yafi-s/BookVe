import { existsSync } from 'node:fs';
import { defineConfig } from '@playwright/test';

// Use a Chromium that is already installed when there is one; otherwise Playwright's own.
const installed = process.env.CHROMIUM_PATH ?? '/opt/pw-browsers/chromium';

export default defineConfig({
  testDir: 'e2e',
  workers: 2,
  reporter: 'list',
  use: { launchOptions: existsSync(installed) ? { executablePath: installed } : {} },
  projects: [
    { name: 'demo', testMatch: 'demo.spec.ts', use: { baseURL: 'http://localhost:4173' } },
    { name: 'api', testMatch: 'api.spec.ts', use: { baseURL: 'http://localhost:4174' } },
  ],
  webServer: [
    { command: 'npx vite build --mode demo --outDir dist-demo && npx vite preview --outDir dist-demo --port 4173 --strictPort --bypass-lock', port: 4173 },
    { command: 'npx vite build && npx vite preview --port 4174 --strictPort --bypass-lock', port: 4174, env: { VITE_API_URL: 'http://api.test' } },
  ],
});
