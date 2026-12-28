import { defineConfig } from "@playwright/test";

const PORT = 4179;

// Needs a built interface: `pnpm build && pnpm e2e`. E2E_WEB_DIR points to it
// when it was built somewhere else, PLAYWRIGHT_CHROMIUM_EXECUTABLE to a browser
// other than the one Playwright downloads.
export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/.output",
  // One mock backend with one state.
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: "en-US",
    trace: "off",
    screenshot: "only-on-failure",
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
    },
  },
  webServer: {
    command: `node e2e/mock-server.mjs ${PORT} "${process.env.E2E_WEB_DIR ?? ""}"`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
  },
});
