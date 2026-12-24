import { defineConfig } from '@playwright/test';

// testMatch keeps the `*.test.mjs` unit files (node --test) out of Playwright.
export default defineConfig({
  testDir: './tests',
  testMatch: /.*\.spec\.mjs/,
  timeout: 90000,
  workers: 1,
  reporter: 'list',
  webServer: {
    command: 'node tests/echo_server.mjs',
    url: 'http://127.0.0.1:5399/',
    env: { PORT: '5399' },
    reuseExistingServer: false,
  },
});
