import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'

export class Rpc {
  private child
  private seq = 0
  private waiting = new Map<number, { resolve: (x: any) => void; reject: (e: Error) => void }>()
  private stopped = false
  constructor(cwd: string, onEvent: (method: string, params: any) => void, bridge?: string) {
    this.child = spawn(
      bridge || 'codex',
      bridge ? ['app-server'] : ['app-server', '--listen', 'stdio://'],
      {
        cwd,
        stdio: ['pipe', 'pipe', 'ignore'],
      },
    )
    const stop = () => {
      this.stopped = true
      for (const p of this.waiting.values())
        p.reject(new Error('Servidor Codex indisponível. Reconecte o gateway.'))
      this.waiting.clear()
    }
    this.child.once('error', stop).once('exit', stop)
    this.child.stdin.on('error', stop)
    createInterface({ input: this.child.stdout }).on('line', (line) => {
      let m
      try {
        m = JSON.parse(line)
      } catch {
        return
      }
      if (m.method && m.id != null) {
        this.send({ id: m.id, error: { code: -32601, message: 'Interactive tools are disabled' } })
      } else if (m.method) onEvent(m.method, m.params)
      else {
        const p = this.waiting.get(m.id)
        if (!p) return
        this.waiting.delete(m.id)
        if (m.error)
          p.reject(
            new Error(
              'Codex recusou a operação ' + m.error.code + '. Confira o login e a versão da CLI.',
            ),
          )
        else p.resolve(m.result)
      }
    })
  }
  private send(obj: object) {
    this.child.stdin.write(JSON.stringify(obj) + '\n')
  }
  async call(method: string, params: object = {}): Promise<any> {
    if (this.stopped) throw new Error('Codex indisponível. Reconecte o gateway.')
    const id = ++this.seq
    let timer: NodeJS.Timeout | undefined
    try {
      return await new Promise((resolve, reject) => {
        timer = setTimeout(
          () => reject(new Error('Tempo de resposta esgotado. Confira a sessão antes de reenviar.')),
          25000,
        )
        this.waiting.set(id, { resolve, reject })
        this.send({ method, id, params })
      })
    } finally {
      clearTimeout(timer)
      this.waiting.delete(id)
    }
  }
  async init() {
    const r = await this.call('initialize', {
      clientInfo: { name: 'vibegateway', title: 'VibeGateway', version: '0.1.0' },
      capabilities: { experimentalApi: true },
    })
    this.send({ method: 'initialized' })
    return r.userAgent?.split(' ')[0] || 'Codex'
  }
  async close() {
    if (this.stopped) return
    const exited = new Promise<void>((done) => this.child.once('close', () => done()))
    this.child.stdin.end()
    const kill = setTimeout(() => this.child.kill('SIGKILL'), 3000)
    await exited
    clearTimeout(kill)
  }
}
