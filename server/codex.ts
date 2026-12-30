import { basename } from 'node:path'
import { Rpc } from './rpc'
import type { Session, Snapshot, History, Message, Limit } from '../shared/types'

const policy = { sandbox: 'read-only', approvalPolicy: 'never' }
export function transcript(turns: any[]): Message[] {
  const messages: Message[] = []
  for (const turn of turns) {
    for (const i of turn.items || []) {
      if (i.type === 'agentMessage') messages.push({ role: 'agent', text: i.text })
      if (i.type === 'userMessage')
        messages.push({
          role: 'user',
          text: i.content.map((c: any) => (c.type === 'text' ? c.text : '[Anexo]')).join('\n'),
        })
    }
    if (turn.status === 'failed' || turn.status === 'interrupted')
      messages.push({
        role: 'error',
        text:
          turn.error?.codexErrorInfo === 'usageLimitExceeded'
            ? 'Limite atingido. Aguarde a renovação para continuar.'
            : turn.status === 'failed'
              ? 'A execução falhou. Confira o Codex antes de reenviar.'
              : 'Execução interrompida.',
      })
  }
  return messages
}
export class Gateway {
  private rpc: Pick<Rpc, 'init' | 'call' | 'close'>
  private partial = new Map<string, { itemId: string; text: string }>()
  private version: Promise<string>
  private known = new Set<string>()
  private sending = new Set<string>()
  private running = new Map<string, string>()
  private limits: Limit[] = []
  private expires = 0
  private identity = ''
  private changed = false
  constructor(
    private cwd: string,
    factory = (
      path: string,
      listener: (method: string, params: any) => void,
    ): Pick<Rpc, 'init' | 'call' | 'close'> => new Rpc(path, listener),
  ) {
    this.rpc = factory(cwd, (method, p) => {
      if (method === 'turn/started') {
        this.partial.delete(p.threadId)
        this.running.set(p.threadId, p.turn.id)
      }
      if (method === 'item/agentMessage/delta' && this.running.get(p.threadId) === p.turnId) {
        const previous = this.partial.get(p.threadId)
        const text = (previous && previous.itemId === p.itemId ? previous.text : '') + p.delta
        this.partial.set(p.threadId, { itemId: p.itemId, text: text.slice(-128000) })
      }
      if (method === 'turn/completed' && this.running.get(p.threadId) === p.turn.id) {
        this.running.delete(p.threadId)
        this.partial.delete(p.threadId)
      }
      if (method === 'account/rateLimits/updated') this.expires = 0
      if (method === 'account/updated' && this.identity) this.changed = true
    })
    this.version = this.rpc.init()
    this.version.catch(() => {})
  }
  private async check(id?: string) {
    await this.version
    const { account, userId } = await this.rpc.call('account/read', { refreshToken: false })
    if (account?.type !== 'chatgpt' || !account.email)
      throw new Error('Faça login no Codex com o ChatGPT e reconecte o gateway.')
    const identity = JSON.stringify([userId, account.email, account.workspaceName])
    if (this.changed || (this.identity && identity !== this.identity)) {
      this.changed = true
      throw new Error('A conta mudou. Reinicie o gateway para continuar.')
    }
    this.identity = identity
    if (id !== undefined && !this.known.has(id))
      throw new Error('Sessão fora deste projeto ou desta conta.')
    return account.planType
  }
  get busy() {
    return this.sending.size > 0 || this.running.size > 0
  }
  async snapshot(): Promise<Snapshot> {
    const plan = await this.check()
    const list = await this.rpc.call('thread/list', {
      cwd: this.cwd,
      currentAccountOnly: true,
      archived: false,
      limit: 100,
      sortKey: 'updated_at',
    })
    const sessions: Session[] = list.data
      .filter((t: any) => t.cwd === this.cwd)
      .map((t: any) => {
        this.known.add(t.id)
        return {
          id: t.id,
          title: t.name || t.preview?.slice(0, 100) || 'Sem título',
          model: t.model || 'Codex',
          project: basename(this.cwd),
          created: t.createdAt * 1000,
          updated: t.updatedAt * 1000,
          status:
            this.running.has(t.id) || t.status.type === 'active'
              ? 'active'
              : t.status.type === 'systemError'
                ? 'error'
                : 'idle',
        }
      })
    if (Date.now() > this.expires) {
      this.expires = Date.now() + 60000
      const r = await this.rpc.call('account/rateLimits/read').catch(() => null)
      this.limits = [r?.rateLimits?.primary, r?.rateLimits?.secondary].filter(Boolean)
    }
    return {
      sessions,
      limits: this.limits,
      plan,
      project: basename(this.cwd),
      version: await this.version,
      demo: false,
      more: !!list.nextCursor,
    }
  }
  progress(id: string) {
    if (this.changed || !this.known.has(id)) throw new Error('Sessão indisponível.')
    return { active: this.running.has(id), text: this.partial.get(id)?.text || '' }
  }
  async history(id: string, cursor?: string): Promise<History> {
    await this.check(id)
    const r = await this.rpc.call('thread/turns/list', {
      threadId: id,
      itemsView: 'full',
      sortDirection: 'desc',
      limit: 20,
      cursor,
    })
    return {
      messages: transcript([...r.data].reverse()),
      active: this.running.has(id) || r.data[0]?.status === 'inProgress',
      cursor: r.nextCursor,
    }
  }
  async send(id: string, text: string) {
    if (this.sending.has(id) || this.running.has(id)) throw new Error('Já há uma execução em andamento.')
    this.sending.add(id)
    try {
      await this.check(id || undefined)
      const { thread } = id
        ? await this.rpc.call('thread/resume', { threadId: id, excludeTurns: true, ...policy })
        : await this.rpc.call('thread/start', { cwd: this.cwd, ...policy })
      if (thread.cwd !== this.cwd || (id && thread.id !== id) || thread.status.type === 'active')
        throw new Error('Projeto diferente ou sessão ocupada.')
      this.known.add(thread.id)
      const { turn } = await this.rpc.call('turn/start', {
        threadId: thread.id,
        input: [{ type: 'text', text, text_elements: [] }],
        approvalPolicy: 'never',
        sandboxPolicy: { type: 'readOnly', networkAccess: false },
      })
      if (turn.status === 'inProgress' && !this.running.has(thread.id))
        this.running.set(thread.id, turn.id)
      return { id: thread.id }
    } finally {
      this.sending.delete(id)
    }
  }
  async interrupt(id: string) {
    await this.check(id)
    const turnId = this.running.get(id)
    if (!turnId) throw new Error('Nenhuma execução deste gateway para interromper.')
    await this.rpc.call('turn/interrupt', { threadId: id, turnId })
    return {}
  }
  close() {
    return this.rpc.close()
  }
}
