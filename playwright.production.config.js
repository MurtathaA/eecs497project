import { randomBytes } from 'node:crypto';
import { defineConfig } from '@playwright/test';
process.env.VD_E2E_PASSWORD ??= randomBytes(24).toString('hex');
export default defineConfig({
  outputDir:"test-results/production",
  testDir:'./tests/production-browser',
  use:{baseURL:'http://127.0.0.1:5059',trace:'retain-on-failure'},
  webServer:{command:'.venv/bin/python tests/support/auth_server.py',url:'http://127.0.0.1:5059/api/health',reuseExistingServer:false,env:{FRONTEND_DIST:'dist',VD_E2E_PORT:'5059'}},
});
