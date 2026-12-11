import { randomBytes } from "node:crypto";
import { defineConfig } from "@playwright/test";

process.env.VD_E2E_PASSWORD ??= randomBytes(24).toString("hex");

export default defineConfig({
  outputDir:"test-results/browser",
  testDir: "./tests/browser",
  fullyParallel: true,
  use: { baseURL: "http://127.0.0.1:5173", trace: "retain-on-failure" },
  webServer: [
    { command: ".venv/bin/python tests/support/auth_server.py", url: "http://127.0.0.1:5058/api/health", reuseExistingServer: false },
    { command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort", url: "http://127.0.0.1:5173", reuseExistingServer: false, env: { API_PROXY_TARGET: "http://127.0.0.1:5058" } },
  ],
});
