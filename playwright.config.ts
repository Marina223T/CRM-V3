import { defineConfig } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const cachedShell = path.join(
  process.env.LOCALAPPDATA || '',
  'ms-playwright',
  'chromium_headless_shell-1243',
  'chrome-headless-shell-win64',
  'chrome-headless-shell.exe',
)

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  timeout: 60_000,
  retries: 0,
  use: {
    baseURL: 'http://localhost:3000',
    headless: true,
    launchOptions: fs.existsSync(cachedShell) ? { executablePath: cachedShell } : undefined,
  },
})
