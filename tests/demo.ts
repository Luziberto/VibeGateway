import type { Session, Snapshot, History } from '../shared/types'
const now = Date.now()
const projects = ['VibeGateway', 'Workspace', 'Design System', 'API Core']
const samples = [
  ['Implementar autenticação OAuth', 0, 2, 'active'],
  ['Refatorar gerenciamento de perfis', 1, 12, 'idle'],
  ['Criar componentes do dashboard', 2, 35, 'idle'],
  ['Otimizar consultas do PostgreSQL', 3, 68, 'idle'],
  ['Revisar fluxo de reconexão', 0, 132, 'error'],
  ['Atualizar documentação da API', 3, 254, 'idle'],
  ['Ajustar layout responsivo', 2, 411, 'idle'],
  ['Validar integração com Codex', 1, 547, 'idle'],
] as const
const daily = [1, 2, 4, 1, 3, 2, 4, 5, 2, 5, 6, 3, 2, 4, 5, 3, 4, 6, 5, 8, 4, 6, 3, 5, 9, 6, 7, 12, 8, 8]
const sessions: Session[] = []
for (let day = 0; day < daily.length; day++) {
  const date = new Date()
  date.setDate(date.getDate() - day)
  date.setHours(0, 0, 0, 0)
  for (let j = 0; j < daily[29 - day]; j++) {
    const [title, p, min, status] = samples[(j + day) % samples.length]
    const updated =
      day === 0 ? Math.max(date.getTime(), now - min * 60000) : date.getTime() + (20 - j) * 3600000
    sessions.push({
      id: 'demo-' + sessions.length,
      title: day ? title + ' · ' + (day + 1) : title,
      project: projects[p],
      created: updated,
      updated,
      status: day ? 'idle' : status,
      model: j % 3 === 1 ? 'GPT-5.4 mini' : 'GPT-5.4',
    })
  }
}
export const demo: Snapshot = {
  sessions,
  plan: 'Pro',
  version: 'Simulador local',
  project: 'VibeGateway',
  demo: true,
  limits: [
    { usedPercent: 64, windowDurationMins: 300, resetsAt: now / 1000 + 8040 },
    { usedPercent: 38, windowDurationMins: 10080, resetsAt: now / 1000 + 277200 },
  ],
}
const histories = new Map<string, History>()
export function historyFor(s: Session): History {
  if (!histories.has(s.id))
    histories.set(s.id, {
      active: s.status === 'active',
      messages: [
        { role: 'user', text: s.title },
        {
          role: 'agent',
          text:
            'Vou revisar **' +
            s.project +
            '** e organizar a tarefa em três etapas.\n\n1. Verificar a implementação atual.\n2. Identificar dependências e riscos.\n3. Validar o comportamento com testes.',
        },
        ...(s.status === 'error'
          ? [{ role: 'error' as const, text: 'Conexão interrompida na simulação.' }]
          : []),
      ],
    })
  return histories.get(s.id)!
}
export function simulate(s: Session | undefined, text: string) {
  if (!s) {
    s = {
      id: crypto.randomUUID(),
      title: text.slice(0, 70),
      status: 'idle',
      project: demo.project,
      created: Date.now(),
      updated: Date.now(),
      model: 'GPT-5.4',
    }
    sessions.unshift(s)
    histories.set(s.id, { messages: [], active: false })
  }
  const h = historyFor(s)
  h.messages.push(
    { role: 'user', text },
    {
      role: 'agent',
      text: 'Mensagem registrada nesta demonstração. Conecte o **Codex local** para obter uma resposta real.',
    },
  )
  s.updated = Date.now()
  return s.id
}
