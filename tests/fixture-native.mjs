// Protocol fixture for Rust adapter tests. No login, network or project access.
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
const reply = (v) => console.log(JSON.stringify(v))
const thread = {
  id: 't',
  cwd: '/fixture',
  status: { type: 'idle' },
  createdAt: 1,
  updatedAt: 2,
  preview: 'Mock',
}
let index = 0
let active = 'a'
function sessions() {
  return { activeSessionId: active, sessions: ['a', 'b'].map(sessionId => ({
    sessionId, selectedWorkspaceAccountId: 'workspace-' + sessionId,
    isActive: active === sessionId, email: sessionId + '@example.invalid',
  })) }
}
for await (const line of createInterface({ input: process.stdin })) {
  const { id, method, params: p } = JSON.parse(line)
  let result = {}
  switch (method) {
    case 'initialize':
      result = { userAgent: 'mock' }
      break
    case 'initialized':
      continue
    case 'accountSession/list':
      result = sessions()
      break
    case 'accountSession/switch':
      assert.equal(p.accountId, 'workspace-' + p.sessionId)
      active = p.sessionId
      result = sessions()
      break
    case 'account/read':
      result = { account: { type: 'chatgpt', email: active + '@example.invalid', planType: 'test' } }
      break
    case 'thread/list':
      assert.equal(p.currentAccountOnly, true)
      result = { data: [thread, { ...thread, id: 'outside', cwd: '/elsewhere' }] }
      break
    case 'account/rateLimits/read':
      result = { rateLimits: { primary: { usedPercent: 22 } } }
      break
    case 'thread/start':
    case 'thread/resume':
      assert.equal(p.sandbox, 'read-only')
      assert.equal(p.approvalPolicy, 'never')
      if (index) assert.equal(p.threadId, 't')
      result = { thread }
      break
    case 'turn/start': {
      assert.equal(p.threadId, 't')
      assert.deepEqual(p.sandboxPolicy, { type: 'readOnly', networkAccess: false })
      const turn = { id: String(++index), status: 'inProgress' }
      reply({ method: 'turn/started', params: { turn, threadId: 't' } })
      reply({
        method: 'item/agentMessage/delta',
        params: { threadId: 't', turnId: turn.id, itemId: 'a', delta: 'stream' },
      })
      result = { turn }
      break
    }
    case 'turn/interrupt':
      assert.equal(p.turnId, String(index))
      reply({ method: 'turn/completed', params: { turn: { id: p.turnId }, threadId: 't' } })
      break
    case 'thread/turns/list':
      result = { data: [{ items: [{ type: 'agentMessage', text: 'ok' }] }] }
      break
    default:
      throw Error(method)
  }
  reply({ id, result })
}
