import { _electron as electron } from '@playwright/test'
import { mkdtemp, rm } from 'node:fs/promises'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { execFileSync } from 'node:child_process'
import { setTimeout as delay } from 'node:timers/promises'
const dir = await mkdtemp(join(tmpdir(), 'vg-ram-'))
const app = await electron.launch({ args: ['.', '--user-data-dir=' + dir] })
async function measure(label) {
  await delay(3000)
  const pids = new Set([app.process().pid])
  const rows = execFileSync('ps', ['-eo', 'pid=,ppid='], { encoding: 'utf8' })
    .trim()
    .split('\n')
    .map((line) => line.trim().split(/\s+/).map(Number))
  for (let n = 0; n < 10; n++) for (const [id, parent] of rows) if (pids.has(parent)) pids.add(id)
  let total = 0,
    count = 0
  for (const pid of pids) {
    try {
      total += Number(readFileSync('/proc/' + pid + '/smaps_rollup', 'utf8').match(/^Pss:\s+(\d+)/m)[1])
      count++
    } catch {}
  }
  console.log(label, { MiB: Math.round(total / 1024), processes: count, expected: pids.size })
}
try {
  const page = await app.firstWindow()
  await page.waitForSelector('.desktop .connection')
  await measure('Aberto')
  if ((await page.evaluate(() => window.desktop.invoke('state'))).tray) {
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close())
    await measure('Bandeja')
    await app.evaluate(({ app }) => app.emit('activate'))
    await app.firstWindow().then((p) => p.waitForSelector('.desktop .connection'))
  }
} finally {
  await app.close()
  await rm(dir, { recursive: true, force: true, maxRetries: 4 })
}
