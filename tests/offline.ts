// Smoke test of the installed CLI against a local, deterministic Responses endpoint.
import { createServer } from 'node:http'
import { mkdtemp, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
import { spawn, spawnSync } from 'node:child_process'
import { createInterface } from 'node:readline'
import { strict as assert } from 'node:assert'
import { Rpc } from '../server/rpc'
const dir = await mkdtemp(join(tmpdir(), 'vg-test-'))
const server = createServer(async (req, res) => {
  for await (const _ of req) {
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
[model_providers.fixture]
name="Local"
base_url="http://127.0.0.1:${addr.port}/v1"
wire_api="responses"
`,
)
let finished: ((v: string) => void) | undefined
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
  const { thread } = await rpc.call('thread/start', { cwd: dir, ...policy })
  for (let n = 1; n <= 2; n++) {
    if (n === 2) {
      if (supervisor) {
        await rpc.close()
        assert.equal(String(status().codexPid), process.env.VIBEGATEWAY_SERVER_PID)
        rpc = client()
        await rpc.init()
      }
      const resumed: { thread: { id: string } } = await rpc.call('thread/resume', { threadId: thread.id, excludeTurns: true, ...policy })
      assert.equal(resumed.thread.id, thread.id)
    }
    const done = new Promise<string>((resolve, reject) => {
      finished = resolve
      setTimeout(() => reject(Error('timeout')), 15000).unref()
    })
    await rpc.call('turn/start', {
      threadId: thread.id,
      approvalPolicy: 'never',
      sandboxPolicy: { type: 'readOnly', networkAccess: false },
      input: [{ type: 'text', text: 'Ping', text_elements: [] }],
    })
    assert.equal(await done, 'completed')
    const r: { data: { items: {text?: string}[] }[] } = await rpc.call('thread/turns/list', {
      threadId: thread.id,
      limit: 20,
      itemsView: 'full',
      sortDirection: 'desc',
    })
    assert.equal(r.data.length, n)
    assert.ok(r.data[0].items.some((i) => i.text === 'LOCAL_OK'))
    console.log('OK: ' + n + ' turno(s) no mesmo chat com modelo simulado.')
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
