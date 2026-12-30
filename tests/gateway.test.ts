import { test } from 'node:test'
import assert from 'node:assert/strict'
import { Gateway, transcript } from '../server/codex'

function fixture() {
  const calls: { method: string; p: any }[] = []
  let notify!: (name: string, event: any) => void
  const user = {
    userId: 'local',
    account: { type: 'chatgpt', email: 'test@example.invalid', planType: 'pro' },
  }
  const gateway = new Gateway('/project', (_, listener) => {
    notify = listener
    return {
      init: async () => 'test',
      close: async () => {},
      call: async (method, p: any) => {
        calls.push({ method, p })
        switch (method) {
          case 'account/read':
            return user
          case 'thread/list':
            return {
              data: [
                { id: 'a', cwd: '/project', status: { type: 'idle' } },
                { id: 'other', cwd: '/private' },
              ],
            }
          case 'account/rateLimits/read':
            return { rateLimits: { primary: { usedPercent: 80 } } }
          case 'thread/resume':
          case 'thread/start':
            return { thread: { id: p.threadId || 'b', cwd: '/project', status: { type: 'idle' } } }
          case 'turn/start':
            return { turn: { id: 't', status: 'inProgress' } }
          case 'turn/interrupt':
            return {}
          case 'thread/turns/list':
            return {
              data: [
                { items: [{ type: 'agentMessage', text: 'resposta' }] },
                { items: [{ type: 'userMessage', content: [{ type: 'text', text: 'pergunta' }] }] },
              ],
            }
          default:
            throw new Error(method)
        }
      },
    }
  })
  return { gateway, calls, user, notify }
}
test('filtra projeto, conta e bloqueia sessões desconhecidas', async () => {
  const { gateway, calls, user } = fixture()
  const s = await gateway.snapshot()
  assert.equal(s.sessions.length, 1)
  assert.equal(s.limits[0].usedPercent, 80)
  assert.equal(calls.find((c) => c.method === 'thread/list')?.p.currentAccountOnly, true)
  await assert.rejects(gateway.history('other'))
  await assert.rejects(gateway.send('other', 'olá'))
  user.userId = 'outro'
  await assert.rejects(gateway.send('a', 'olá'))
  assert.ok(!calls.some((c) => c.method === 'turn/start'))
})
test('retoma com leitura, recebe texto incremental e impede envio duplicado', async () => {
  const { gateway, calls, notify } = fixture()
  await gateway.snapshot()
  const first = gateway.send('a', 'pergunta')
  await assert.rejects(gateway.send('a', 'outra'))
  await first
  assert.equal(calls.find((c) => c.method === 'thread/resume')?.p.sandbox, 'read-only')
  assert.deepEqual(calls.find((c) => c.method === 'turn/start')?.p.sandboxPolicy, {
    type: 'readOnly',
    networkAccess: false,
  })
  for (const delta of ['um', ' dois'])
    notify('item/agentMessage/delta', { threadId: 'a', turnId: 't', itemId: '1', delta })
  assert.deepEqual(gateway.progress('a'), { active: true, text: 'um dois' })
  await gateway.interrupt('a')
  notify('turn/completed', { threadId: 'a', turn: { id: 't' } })
  assert.equal(gateway.progress('a').active, false)
  assert.deepEqual(
    (await gateway.history('a')).messages.map((m) => m.role),
    ['user', 'agent'],
  )
})
test('nova sessão, mudança de identidade e limite atingido', async () => {
  const { gateway, notify } = fixture()
  const { id } = await gateway.send('', 'iniciar')
  assert.equal(id, 'b')
  notify('account/updated', {})
  assert.throws(() => gateway.progress(id))
  await assert.rejects(gateway.history(id))
  const messages = transcript([
    {
      status: 'failed',
      error: { codexErrorInfo: 'usageLimitExceeded' },
      items: [{ type: 'reasoning', text: 'private' }],
    },
  ])
  assert.equal(messages.length, 1)
  assert.match(messages[0].text, /Limite atingido/)
})
