// Smoke test of the installed CLI against a local, deterministic Responses endpoint.
import { createServer } from 'node:http'
import { mkdtemp, writeFile, rm, copyFile, mkdir } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
import { spawn, spawnSync } from 'node:child_process'
import { createInterface } from 'node:readline'
import { strict as assert } from 'node:assert'
import { Rpc } from '../server/rpc'
const dir = await mkdtemp(join(tmpdir(), 'vg-test-'))
const project = join(dir, 'project')
await mkdir(project)
await mkdir(join(project, '.git'))
await copyFile('AGENTS.md', join(project, 'AGENTS.md'))
let graphHints = 0
const server = createServer(async (req, res) => {
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  if (req.url?.endsWith('/responses')) {
    const body = Buffer.concat(chunks).toString()
    graphHints = body.split('npm run -s graph -- callers NAME').length - 1
  }
  const item = {
    type: 'message',
    role: 'assistant',
    id: 'msg_test',
    content: [{ type: 'output_text', text: 'LOCAL_OK', annotations: [] }],
  }
  res.writeHead(200, { 'Content-Type': 'text/event-stream' })
  for (const e of [
    { type: 'response.created', response: { id: 'resp_test', status: 'in_progress' } },
    { type: 'response.output_item.added', output_index: 0, item: { ...item, content: [] } },
    {
      type: 'response.output_text.delta',
      item_id: item.id,
      output_index: 0,
      content_index: 0,
      delta: 'LOCAL_OK',
    },
    { type: 'response.output_item.done', output_index: 0, item },
    { type: 'response.completed', response: { id: 'resp_test', status: 'completed', output: [item] } },
  ])
    res.write('event: ' + e.type + '\ndata: ' + JSON.stringify(e) + '\n\n')
  res.end()
})
server.listen(0, '127.0.0.1')
await once(server, 'listening')
const addr = server.address()
if (!addr || typeof addr === 'string') throw Error('Listener')
process.env.CODEX_HOME = dir
process.env.HOME = dir
for (const key of Object.keys(process.env))
  if (/API_KEY|TOKEN|AUTH|^OPENAI/.test(key)) delete process.env[key]
await writeFile(
  join(dir, 'config.toml'),
  `model_provider="fixture"
model="gpt-5.4"
[projects."${project}"]
trust_level="trusted"
[model_providers.fixture]
name="Local"
base_url="http://127.0.0.1:${addr.port}/v1"
wire_api="responses"
`,
)
let finished: ((v: string) => void) | undefined
const transfer = process.env.VIBE_TEST_TRANSFER === '1'
const executable = process.env.VIBE_TEST_BRIDGE
process.env.XDG_DATA_HOME = join(dir, 'data')
delete process.env.VIBEGATEWAY_SERVER_PID
const supervisor = process.env.VIBE_TEST_SERVER && executable
  ? spawn(executable, ['--server'], { cwd: dir, stdio: ['ignore', 'pipe', 'inherit'] })
  : null
const stopped = supervisor && once(supervisor, 'exit')
const status = () => JSON.parse(spawnSync(executable!, ['--server-status'], {encoding:'utf8'}).stdout)
function client() { return new Rpc(
  dir,
  (name, p) => {
    if (name === 'turn/completed') finished?.(p.turn.status)
  },
  executable,
) }
let rpc: Rpc | undefined
try {
  if (supervisor) {
    const lines = createInterface({input:supervisor.stdout})
    const [line] = await once(lines, 'line', {signal:AbortSignal.timeout(25000)})
    const ready = JSON.parse(line)
    assert.equal(ready.pid, supervisor.pid)
    assert.equal(ready.ready, true)
    assert.deepEqual(status(), ready)
    const duplicate = spawnSync(executable!, ['--server'], {encoding:'utf8', timeout:3000})
    assert.equal(duplicate.status, 1)
    assert.match(duplicate.stderr, /Já existe um servidor/)
    process.env.VIBEGATEWAY_SERVER_PID = String(ready.codexPid)
  }
  rpc = client()
  await rpc.init()
  const policy = { approvalPolicy: 'never', sandbox: 'read-only' }
  const { thread } = await rpc.call('thread/start', { cwd: project, ...policy })
  const other = join(dir, 'second-profile')
  const fresh = join(dir, 'third-profile')
  let active = dir
  let expectedIds: string[] = []
  const prompts: string[] = []
  const turns = async () => (await rpc!.call('thread/turns/list', {
    threadId: thread.id, limit: 20, itemsView: 'full', sortDirection: 'asc',
  })).data as {id: string, items: {text?: string, type: string, content?: {text?: string}[]}[]}[]
  async function switchProfile(destination: string) {
    const source = (await rpc!.call('thread/read', {threadId: thread.id, includeTurns: false})).thread
    await rpc!.close()
    const result = spawnSync('python3', ['-IB', '-c', `
import runpy, sys
from pathlib import Path
lib = runpy.run_path("native/src/library.py")
stage = runpy.run_path("native/src/failover.py", init_globals={"database":lib["database"]})["stage_history"]
print(stage(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]))
`, active, destination, source.path, thread.id], {encoding: 'utf8'})
    assert.equal(result.status, 0, result.stderr)
    const path = result.stdout.trim()
    active = destination
    process.env.CODEX_HOME = active
    rpc = client()
    await rpc.init()
    const resumed = await rpc.call('thread/resume', {threadId: thread.id, path, excludeTurns: true, ...policy})
    assert.equal(resumed.thread.id, thread.id)
    assert.equal(resumed.thread.path, path)
    assert.deepEqual((await turns()).map(t => t.id), expectedIds)
  }
  if (transfer) {
    for (const home of [other, fresh]) {
      await mkdir(home)
      await copyFile(join(dir, 'config.toml'), join(home, 'config.toml'))
    }
  }
  for (let n = 1; n <= (transfer ? 6 : 2); n++) {
    if (transfer && n === 2) await switchProfile(other)
    if (!transfer && n === 2) {
      if (supervisor) {
        await rpc.close()
        assert.equal(String(status().codexPid), process.env.VIBEGATEWAY_SERVER_PID)
        rpc = client()
        await rpc.init()
      }
      const resumed: { thread: { id: string } } = await rpc.call('thread/resume', { threadId: thread.id, excludeTurns: true, ...policy })
      assert.equal(resumed.thread.id, thread.id)
    }
    if (transfer && n === 3) {
      const beforeTurnId = expectedIds.pop()
      prompts.pop()
      await rpc.call('thread/revert', {threadId: thread.id, beforeTurnId})
      assert.deepEqual((await turns()).map(t => t.id), expectedIds)
    }
    // Resume a replacement rollout first on a fresh profile, then on its
    // original profile, then on one that only saw the first turn.
    if (transfer && n === 4) await switchProfile(fresh)
    if (transfer && n === 5) await switchProfile(other)
    if (transfer && n === 6) await switchProfile(dir)
    const done = new Promise<string>((resolve, reject) => {
      finished = resolve
      setTimeout(() => reject(Error('timeout')), 15000).unref()
    })
    graphHints = 0
    await rpc.call('turn/start', {
      threadId: thread.id,
      approvalPolicy: 'never',
      sandboxPolicy: { type: 'readOnly', networkAccess: false },
      input: [{ type: 'text', text: transfer ? 'Ping ' + n : 'Ping', text_elements: [] }],
    })
    assert.equal(await done, 'completed')
    assert.equal(graphHints, 1, 'Expected one project Graphify instruction per request')
    const history = await turns()
    const ids = history.map(t => t.id)
    assert.deepEqual(ids.slice(0, -1), expectedIds)
    expectedIds = ids
    prompts.push(transfer ? 'Ping ' + n : 'Ping')
    assert.equal(history.length, prompts.length)
    for (const [index, turn] of history.entries()) {
      assert.ok(turn.items.some(i => i.text === 'LOCAL_OK'))
      assert.ok(turn.items.some(i => i.type === 'userMessage' && i.content?.[0]?.text === prompts[index]))
    }
    console.log('OK: ' + history.length + ' turno(s) no mesmo chat com modelo simulado.')
  }
} finally {
  await rpc?.close()
  if (supervisor) {
    supervisor.kill('SIGTERM')
    await stopped
    assert.equal(status().ready, false)
    if (process.env.VIBEGATEWAY_SERVER_PID) {
      const pid = Number(process.env.VIBEGATEWAY_SERVER_PID)
      assert.throws(() => process.kill(pid, 0), {code: 'ESRCH'})
    }
  }
  server.close()
  await rm(dir, { recursive: true, force: true })
}
