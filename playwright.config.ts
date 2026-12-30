import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  outputDir: 'test-results',
  timeout: 12000,
  webServer: process.env.CI && !process.env.VG_TEST_URL
    ? { command: 'npm start', url: 'http://127.0.0.1:4173', timeout: 30000 }
    : undefined,
})
