// Linux, use a temporary XDG profile and the smoke-enabled binaries.
import { spawn, execFileSync } from 'node:child_process'
import { mkdirSync, writeFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { resolve, join } from 'node:path'
import { setTimeout as wait } from 'node:timers/promises'
import assert from 'node:assert/strict'
const dir = mkdtempSync(join(tmpdir(), 'vg-native-'))
const exe = resolve('native/target/release/vibegateway')
const env = {
  ...process.env,
  XDG_CONFIG_HOME: dir,
  XDG_DATA_HOME: dir,
  XDG_CACHE_HOME: dir,
  VIBE_PROJECT: resolve('.'),
}
if (!process.env.VIBE_CHECK_LOCAL) {
  env.CODEX_HOME = join(dir, 'codex-home')
  for (const path of ['codex-home','test-home','vibegateway-native'])
    mkdirSync(join(dir, path), {recursive:true})
  writeFileSync(join(dir,'vibegateway-native/profiles.json'),
    JSON.stringify({profiles:[{id:'test',name:'Teste',home:join(dir,'test-home')}]}))
  writeFileSync(join(dir,'vibegateway-native/library.json'),JSON.stringify({
    accounts:[{id:'test',name:'Teste',connected:true}],projects:[],
  }))
}
const app = spawn(exe, [], { env, stdio: ['ignore', 'ignore', 'pipe'] })
let log = ''
app.stderr.on('data', (s) => {
  log += s
  process.stderr.write(s)
})
const cmd = (...args) => execFileSync(exe, args, { env, timeout: 3000 })
async function expectLog(value) {
  for (let i = 0; i < 240; i++) {
    if (log.includes(value)) return
    if (app.exitCode !== null) break
    await wait(120)
  }
  throw Error('Não encontrado: ' + value)
}
function measure(label) {
  const ids = new Set([app.pid])
  const ps = execFileSync('ps', ['-eo', 'pid=,ppid=,comm='], { encoding: 'utf8' })
    .trim()
    .split('\n')
    .map((l) => l.trim().split(/\s+/))
  for (let i = 0; i < 10; i++) for (const [id, parent] of ps) if (ids.has(+parent)) ids.add(+id)
  let total = 0
  for (const id of ids) {
    const kb = Number(readFileSync('/proc/' + id + '/smaps_rollup', 'utf8').match(/^Pss:\s+(\d+)/m)[1])
    console.log(ps.find((row) => +row[0] === id)[2], (kb / 1024).toFixed(1))
    total += kb
  }
  console.log(label, (total / 1024).toFixed(1), 'MiB PSS')
  return ids.size
}
try {
  await expectLog('"result":"ready"')
  if (!process.env.VIBE_CHECK_LOCAL) assert.match(log, /"rows":0/)
  await wait(1700)
  measure('Aberto')
  cmd('--close')
  await wait(3000)
  const n = measure('Bandeja')
  if (process.env.VIBE_CHECK_LOCAL === '1' && !process.env.VIBE_CHECK_SLEEP) {
    assert.ok(n > 1)
    assert.match(log, /"result":"connected"/)
  } else assert.equal(n, 1)
  cmd()
  await expectLog('"result":"restored"')
  console.log('OK reabertura')
} finally {
  if (app.exitCode === null) {
    try {
      cmd('--quit')
    } catch {}
  }
  for (let i = 0; i < 30 && app.exitCode === null; i++) await wait(100)
  if (app.exitCode === null) app.kill()
  rmSync(dir, { recursive: true, force: true, maxRetries: 3 })
}
