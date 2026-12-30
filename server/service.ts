import { Gateway } from './codex'

export class Service {
  private gateway?: Gateway
  constructor(readonly cwd: string) {}
  get connected() {
    return !!this.gateway
  }
  get busy() {
    return !!this.gateway?.busy
  }
  async request(name: string, body: Record<string, unknown>) {
    const { id = '', cursor, text } = body
    if (typeof id !== 'string' || (cursor !== undefined && typeof cursor !== 'string'))
      throw new Error('Parâmetros inválidos.')
    if (name === 'disconnect') {
      if (this.busy) throw new Error('Aguarde o turno em andamento.')
      await this.close()
      return {}
    }
    if (name === 'connect') this.gateway ??= new Gateway(this.cwd)
    if (!this.gateway) throw new Error('Conecte o Codex local.')
    switch (name) {
      case 'connect':
      case 'snapshot':
        return this.gateway.snapshot()
      case 'progress':
        return this.gateway.progress(id)
      case 'history':
        return this.gateway.history(id, cursor)
      case 'send':
        if (typeof text !== 'string' || !text.trim() || text.length > 16000)
          throw new Error('Mensagem inválida.')
        return this.gateway.send(id, text.trim())
      case 'stop':
        return this.gateway.interrupt(id)
      default:
        throw new Error('Operação desconhecida.')
    }
  }
  async close() {
    const g = this.gateway
    this.gateway = undefined
    await g?.close()
  }
}
