import { t } from './i18n'
import type { Snapshot, Limit } from '../shared/types'

export type Account = { lastUsed?:number; label?:string; stale?: boolean; workspaceId?:string; workspaceName?:string; quotaId?:string; at?: number; limits?: Limit[]; id: string; name: string; plan?: string; connected: boolean }
type Project = { id: number; name: string; aliases?: string[]; roots: string[]; accounts: string[] }
type Chat = {
  id: string; account: string; title: string; project: number | null
  updated: number; updatedMs?: number; created?: number; archived: boolean
  internal?: boolean; backup: boolean; cwd: string
}
export type Catalog = { accounts: Account[]; projects: Project[]; chats: Chat[] }
export function emptyCatalog(): Catalog {
  return { accounts: [], projects: [], chats: [] }
}
export function projectName(library: Catalog, chat: Chat) {
  return chat.project == null ? t('Sem projeto') : library.projects[chat.project].name
}
export function overview(library: Catalog): Snapshot {
  const sessions = library.chats.filter(c => !c.archived && !c.internal).map(c => ({
    id: c.id, title: c.title, project: projectName(library, c),
    created: (c.created ?? c.updated) * 1000, updated: c.updatedMs ?? c.updated * 1000,
    status: 'idle' as const, model: '',
  }))
  return {
    sessions, limits: [], plan: '', project: '', version: t('Desconectado'), demo: false,
  }
}
type TurnSettings = { model?:string; effort?:string; serviceTier?:string|null }
export type Routes = {
  lastSettings?: Record<string,TurnSettings>
  lastUsed?: Record<string,number>
  usage?: Record<string, { at: number; limits: Limit[] }>
  servers?: string[]
  client: string
  clientState?: "draft" | "starting" | "ready" | "unknown" | "waiting"
  identities: Record<string, string | null>
  projects: Record<string, { profile: string; at: number; email?: string } & TurnSettings>
}
type Display = Pick<Account,'name'|'label'|'id'>
export function accountLabel(a:Display, accounts:Display[]=[]){
  const short=(v:Display)=>v.label?.trim() || (v.name===v.id && /^(profile-|chatgpt-|\.codex|.*-com$)/.test(v.id)?'':v.name?.split('@')[0]) || t('Conta')
  const name=short(a)
  const same=accounts.filter(b=>short(b).toLowerCase()===name.toLowerCase()).sort((x,y)=>x.id.localeCompare(y.id))
  const index=same.findIndex(b=>b.id===a.id)
  return same.length>1 && index>=0 ? name+' '+(index+1) : name
}
export function profileName(catalog: Catalog, id?: string) {
  return catalog.accounts.find(a => a.id === id)?.name ?? id ?? '—'
}

export function workspaceLabel(a?:Account) {
  if (!a?.workspaceId) return a?.plan || t('Workspace não identificado')
  const plan = a.plan ?? ''
  const kind = ['team','business'].includes(plan) || plan.startsWith('self_serve_business') ? 'Business'
    : ['free','go','plus','pro','prolite','promax'].includes(plan) ? t('Pessoal ·')+' '+plan : plan || t('Workspace')
  return [kind,a.workspaceName,a.workspaceId.slice(0,8)].filter(Boolean).join(' · ')
}
export function workspaces(accounts:Account[]) {
  const seen=new Set<string>()
  return accounts.filter(a=>{
    if(!a.connected || !a.workspaceId || seen.has(a.workspaceId))return false
    seen.add(a.workspaceId)
    return true
  }).map(a=>({id:a.workspaceId!,label:workspaceLabel(a)+' · '+accountLabel(a,accounts)}))
}
export function sharedWith(a:Account,accounts:Account[]) {
  return a.quotaId ? accounts.filter(b=>b.id!==a.id && b.quotaId===a.quotaId).map(b=>accountLabel(b,accounts)).join(', ') : ''
}

export function ordered(accounts:Account[],ids:string[]=[]){
  const now=Date.now()
  function usage(a:Account){
    if(a.stale || a.connected===false)return 101
    const limits=a.limits?.filter(l=>!l.resetsAt || l.resetsAt*1000>now) || []
    if(limits.some(l=>l.usedPercent>=100))return 102
    const used=limits.find(l=>l.windowDurationMins===10080)?.usedPercent
    return typeof used==='number' && used>=0 && used<100?used:101
  }
  const map=new Map([...accounts].sort((a,b)=>usage(a)-usage(b) || (a.lastUsed||0)-(b.lastUsed||0)).map(a=>[a.id,a]))
  return [...new Set([...ids,...map.keys()])].flatMap(k=>map.has(k)?[map.get(k)!]:[])
}

export function clientStatus(routes?: Routes) {
  switch (routes?.clientState) {
    case 'draft': return t('Troca adiada para proteger o rascunho · tentando novamente')
    case 'starting': return t('Consultando cotas')
    case 'waiting': return t('Sem saldo · aguardando renovação automática')
    case 'unknown': return t('Cota não confirmada · tentando novamente')
    case 'ready': return t('Troca automática ativa')
    default: return routes ? t('Desktop conectado') : t('Último perfil com saldo ao abrir')
  }
}
