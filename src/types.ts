export type Session = {
  id: string
  title: string
  project: string
  created: number
  updated: number
  status: 'active' | 'idle' | 'error'
  model: string
}
export type Limit = { usedPercent: number; windowDurationMins: number; resetsAt: number }
export type Snapshot = {
  sessions: Session[]
  limits: Limit[]
  plan: string
  project: string
  version: string
  demo: boolean
  more?: boolean
}
export type Message = { role: 'user' | 'agent' | 'error'; text: string }
export type History = { messages: Message[]; active: boolean; cursor?: string }
