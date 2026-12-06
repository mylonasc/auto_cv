import { defineConfig, devices } from '@playwright/test';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

/** Opt-in visual E2E against an owned REAL backend on :8019 with temporary data.
 * Run `npm run test:visual`; both servers are started and stopped by Playwright.
 * No external backend is reused; a busy port fails rather than touching user data.
 * Requires local XeLaTeX and poppler-utils on the BACKEND host. No LLM calls
 * are made; only synthetic CVs are compiled. PDFs are attached to the report
 * alongside browser screenshots of rasterized output for human review.
 */
const root = fileURLToPath(new URL('../..', import.meta.url));
const venvPython = fileURLToPath(new URL('../../.venv/bin/python', import.meta.url));
const python = process.env.AUTO_CV_VISUAL_PYTHON || (existsSync(venvPython) ? venvPython : 'python');

export default defineConfig({
  testDir: './tests',
  testMatch: ['render-visual.spec.ts'],
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 180000,
  reporter: 'list',
  outputDir: 'test-results/visual',
  use: {
    baseURL: 'http://127.0.0.1:5189',
    serviceWorkers: 'block',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `"${python}" -m visual_tests.browser_backend`,
      cwd: root,
      url: 'http://127.0.0.1:8019/v1/health',
      reuseExistingServer: false,
    },
    {
      command: 'npm run dev -- --config vite.visual.config.ts --host 127.0.0.1 --port 5189 --strictPort',
      url: 'http://127.0.0.1:5189',
      reuseExistingServer: false,
    },
  ],
});
