import { _electron as electron, expect } from '@playwright/test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
const profile = await mkdtemp(join(tmpdir(), 'vibegateway-ui-'))
const exe = process.env.VIBE_BIN
const app = await electron.launch({
  executablePath: exe,
  args: [...(exe ? [] : ['.']), '--user-data-dir=' + profile],
  env: { ...process.env, VIBE_PROJECT: resolve('.') },
  timeout: 15000,
})
try {
  const page = await app.firstWindow()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error') console.log(m.text().slice(0, 180))
  })
  await expect(page.locator('.desktop .session')).toHaveCount(0)
  const state = await page.evaluate(() => window.desktop.invoke('state'))
  console.log({ tray: state.tray, notifications: state.notifications, packaged: state.packaged })
  expect(await page.evaluate(() => typeof window.require)).toEqual('undefined')
  await page.locator('.theme-btn').click()
  if (!(await page.locator('html.dark').count())) await page.locator('.theme-btn').click()
  await page.waitForTimeout(280)
  await page.screenshot({ path: '/tmp/vibegateway-desktop.png' })
  await page.getByText('Preferences', { exact: true }).first().click()
  await page.locator('#language').selectOption('pt-BR')
  await page.getByText('Salvar preferências').click()
  await expect(page.getByText('Preferências salvas')).toBeVisible()
  await page.locator('.connection').click()
  await expect(page.getByText('Escolher pasta')).toBeVisible()
  if (process.env.VIBE_CHECK_LOCAL) {
    await page.getByText('Conectar Codex local').click()
    await expect(page.locator('.connection')).toContainText('Codex local', { timeout: 30000 })
    await page.locator('.connection').click()
    await page.getByText('Desconectar Codex local').click()
    await expect(page.locator('.connection')).toContainText('Desconectado')
  }
  if (state.tray) {
    await page.getByLabel('Fechar janela').click()
    await expect
      .poll(() => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length))
      .toBe(0)
    await app.evaluate(({ app }) => app.emit('activate'))
    await expect((await app.firstWindow()).locator('.desktop .session')).toHaveCount(0)
  }
  expect(errors).toEqual([])
} finally {
  await app.close()
  await rm(profile, { recursive: true, force: true, maxRetries: 4 })
}
