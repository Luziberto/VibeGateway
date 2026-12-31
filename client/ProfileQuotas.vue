<script setup lang="ts">
import AccountName from './AccountName.vue'
import VSelect from './VSelect.vue'
import { t, locale, translatedError } from './i18n'

import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RefreshCw,Search,Plus,Pencil,Trash2,X,GripVertical } from '@lucide/vue'
import ModelPreferences from './ModelPreferences.vue'
import Failover from './Failover.vue'
import { accountLabel,workspaceLabel,type Catalog,type Routes } from './catalog'
import type { Limit } from '../shared/types'

type Row = { label?:string; session?:string; key?:string; stale?:boolean; connected?:boolean; workspaceId?:string; workspaceName?:string; quotaId?:string; imported?: boolean; id: string; workspace: string | null; name: string; active: boolean; plan?: string; limits?: Limit[]; at?: number }
type Op = 'list' | 'login' | 'switch' | 'sync' | 'refresh'
const emit = defineEmits(['synced','identity','failure'])
const props = defineProps<{ threshold:number; baseProfile?:string; visiblePage: boolean; dashboard:boolean; catalog:Catalog; routes?:Routes; ready:boolean; client:string; now:number; reset: (limit: Limit) => string }>()
const rows = ref<Row[]>([])
const imported = ref<Row[]>([])
const busy = ref(false)
const verifying=ref(false)
const code = ref('')
const added = ref(false)
const cancelling = ref(false)
const loginMethod=ref<'desktop'|'device'>('desktop')
const copied=ref(false)
async function openDevice(){
  try{await window.desktop!.invoke('profileQuotas',{op:'openDevice'})}
  catch{error.value=t('Abra auth.openai.com/codex/device no navegador.')}
}
async function copyCode(){
  try{await navigator.clipboard.writeText(code.value);copied.value=true}
  catch{
    const node=document.querySelector('.sign-in code')
    if(node)window.getSelection()?.selectAllChildren(node)
  }
}
async function cancelLogin(){
  cancelling.value=true
  try { await window.desktop!.invoke('profileQuotas',{op:'cancelLogin'}) }
  catch { cancelling.value=false }
}
const error = ref('')
const pending = ref<Op>()
const key = 'vibegateway.hiddenAccounts'
const hidden = ref<string[]>(JSON.parse(localStorage.getItem(key) || '[]'))
const statusFilter=ref('all')
const target=ref<Row>()
const confirmDialog=ref<HTMLDialogElement>()
const removing=ref(false), removalError=ref('')
const editor=ref<HTMLDialogElement>()
const editing=ref<Row>()
const alias=ref('')
const saving=ref(false)
const nameError=ref('')
const labelOf=(row:Row)=>accountLabel({...row,id:row.key||row.id},props.catalog.accounts)
function edit(row?:Row){
  editing.value=row
  alias.value=row?labelOf(row):''
  nameError.value=''
  editor.value?.showModal()
}
async function submitName(){
  const label=alias.value.trim().replace(/\s+/g,' ')
  const id=editing.value?.key
  if(!label||label.includes('@')||props.catalog.accounts.some(a=>a.id!==id && accountLabel(a,props.catalog.accounts).toLowerCase()===label.toLowerCase())){
    nameError.value=t('Nome inválido ou já utilizado.')
    return
  }
  if(!id){
    editor.value?.close()
    await poll('login',undefined,label)
    return
  }
  saving.value=true
  try{
    if(await window.desktop!.invoke('renameProfile',{id,label})!==true)throw new Error()
    await readImports()
    emit('synced')
    editor.value?.close()
  }catch{nameError.value=t('Nome inválido ou já utilizado.')}
  finally{saving.value=false}
}
function askRemove(row:Row){
  target.value=row
  removalError.value=''
  confirmDialog.value?.showModal()
}
async function remove(){
  const row=target.value
  if(!row?.key || removing.value)return
  removing.value=true
  try{
    const ok=await window.desktop!.invoke('removeProfile',{id:row.key})
    if(ok!==true)throw new Error(t('Falha ao remover o perfil.'))
    if(row.session)hide([...hidden.value,row.session])
    imported.value=imported.value.filter(a=>a.key!==row.key)
    emit('synced')
    confirmDialog.value?.close()
  }catch(e){removalError.value=translatedError(e instanceof Error?e.message:String(e))}
  finally{removing.value=false}
}
const preferred=ref<string[]>([])
const priority=ref<string[]>([]), query=ref(''), sort=ref('priority')
const liveCatalog=computed(()=>({...props.catalog,accounts:props.catalog.accounts.map(a=>{
  const u=props.routes?.usage?.[a.id]
  const lastUsed=props.routes?.lastUsed?.[a.id]
  return u && u.at>=(a.at||0)?{...a,...u,lastUsed,connected:true,stale:false}:{...a,lastUsed}
})}))
const online=computed(()=>props.ready?props.routes?.servers||[]:[])
const last=computed(()=>Object.values(props.routes?.projects||{}).sort((a,b)=>b.at-a.at)[0])
const server=computed(()=>online.value.length>0)
const visible = computed(() => {
  const library = liveCatalog.value.accounts.length ? liveCatalog.value.accounts.map(a=>({...a,key:a.id,id:'import:'+a.id,imported:true,active:false,workspace:null} as Row)) : imported.value
  const linked = library.map(a=>{
    const match=rows.value.find(r=>r.name===a.name && (r.workspace ? r.workspace===a.workspaceId : library.filter(b=>b.name===a.name).length===1))
    if(!match || library.filter(b=>b.name===a.name && b.workspaceId===a.workspaceId).length!==1)return a
    const local=!match.stale && match.limits?.length && (match.at||0)>(a.at||0)
    return {...a,active:match.active,session:match.id,...(local?{limits:match.limits,at:match.at,stale:false}:{})}
  })
  const local = rows.value.filter(r=>!linked.some(a=>'session' in a && a.session===r.id))
  return [...linked,...local.filter(r=>!hidden.value.includes(r.id))]
})
function lastTurn(id:string){
  const row=props.routes?.lastSettings?.[id]
  if(!row?.model)return ''
  return [row.model,row.effort,row.serviceTier==='priority'?'Fast':row.serviceTier&&row.serviceTier!=='default'?row.serviceTier:'Standard'].filter(Boolean).join(' · ')
}
function position(r:Row){return r.key?priority.value.indexOf(r.key)+1:0}
function free(l:Limit){return Math.max(0,Math.min(100,100-l.usedPercent))}
function expired(l:Limit){return !!l.resetsAt && l.resetsAt*1000<=props.now}
function balance(r:Row){return r.stale?-1:Math.min(...(r.limits||[]).filter(l=>!expired(l)).map(free),101)}
function matches(r:Row){
  const key=statusFilter.value
  if(key==='all')return true
  if(key==='shared')return r.quotaId && visible.value.some(x=>x.id!==r.id && x.quotaId===r.quotaId)
  const amount=balance(r)
  if(amount<0 || amount>100 || r.connected===false)return key==='unknown'
  if(key==='available')return amount>0
  if(key==='low')return amount>0 && amount<=100-props.threshold
  return key==='empty' && amount===0
}
const display=computed(()=>visible.value.filter(r=>matches(r) && [labelOf(r),r.name,r.key,r.plan,r.workspaceName].join(' ').toLowerCase().includes(query.value.trim().toLowerCase())).sort((a,b)=>{
  if(sort.value==='name')return labelOf(a).localeCompare(labelOf(b))
  if(sort.value==='balance')return (balance(b)===101?-1:balance(b))-(balance(a)===101?-1:balance(a))
  if(sort.value==='recent')return (b.at||0)-(a.at||0)
  return (position(a)||Infinity)-(position(b)||Infinity)
}))
const orderPanel=ref<InstanceType<typeof Failover>>()
const movable=computed(()=>display.value.flatMap(r=>r.key && priority.value.includes(r.key)?[r.key]:[]))
const enabled=computed(()=>sort.value==='priority' && movable.value.length>1 && orderPanel.value?.ready && orderPanel.value.loaded)
const drag=ref<{id:string;pointer:number;start:number;y:number;over:string;active:boolean}>()
let frame=0
function resetDrag(){
  cancelAnimationFrame(frame)
  drag.value=undefined
}
function reorder(id:string,to:number){
  const ids=movable.value.slice()
  const from=ids.indexOf(id)
  if(!enabled.value || from<0 || to<0 || to>=ids.length || from===to)return
  ids.splice(from,1)
  ids.splice(to,0,id)
  // Only permute visible slots, keeping filtered accounts at their exact ranks.
  const visibleIds=new Set(ids)
  let cursor=0
  const next=priority.value.map(key=>visibleIds.has(key)?ids[cursor++]:key)
  void orderPanel.value?.saveDefault(next.filter(key=>key===id || preferred.value.includes(key)))
}
function togglePreferred(id:string){
  void orderPanel.value?.saveDefault(preferred.value.includes(id)?preferred.value.filter(k=>k!==id):[...preferred.value,id])
}
function begin(e:PointerEvent,row:Row){
  if(!enabled.value || !row.key || !e.isPrimary || e.button!==0 || drag.value)return
  const el=e.target as Element
  const handle=el.closest('.grip')
  if(!handle && (e.pointerType!=='mouse'||el.closest('button,input,select,dialog,.account-help,.row-end')))return
  const card=e.currentTarget as HTMLElement
  card.setPointerCapture(e.pointerId)
  drag.value={id:row.key,pointer:e.pointerId,start:e.clientY,y:e.clientY,over:row.key,active:false}
}
function locate(x:number,y:number){
  const target=document.elementFromPoint(x,y)?.closest<HTMLElement>('.quota-row')
  return target?.dataset.profile||''
}
function move(e:PointerEvent){
  const d=drag.value
  if(!d||d.pointer!==e.pointerId)return
  if(!d.active && Math.abs(e.clientY-d.start)<5)return
  d.active=true
  d.y=e.clientY
  const x=e.clientX
  cancelAnimationFrame(frame)
  function update(){
    if(!d || !drag.value)return
    d.over=locate(x,d.y)
    const speed=d.y<55?-10:d.y>innerHeight-55?10:0
    if(speed){
      window.scrollBy(0,speed)
      frame=requestAnimationFrame(update)
    }
  }
  update()
}
function drop(e:PointerEvent){
  const d=drag.value
  if(!d||d.pointer!==e.pointerId)return
  resetDrag()
  if(d.active)reorder(d.id,movable.value.indexOf(locate(e.clientX,e.clientY)))
}
function cancelKey(e:KeyboardEvent){if(e.key==='Escape')resetDrag()}
watch(()=>[props.visiblePage,sort.value,statusFilter.value,query.value,priority.value.join('\n')],resetDrag)
onMounted(()=>{window.addEventListener('keydown',cancelKey);window.addEventListener('blur',resetDrag)})
onUnmounted(()=>{resetDrag();window.removeEventListener('keydown',cancelKey);window.removeEventListener('blur',resetDrag)})
const clock=(at:number)=>new Date(at).toLocaleTimeString(locale.value,{hour:'2-digit',minute:'2-digit',second:'2-digit'})
async function readImports() {
  const accounts = await window.desktop!.invoke('libraryAccounts')
  if (Array.isArray(accounts)) imported.value = accounts.map(a => ({ ...a, key:a.id, id: 'import:' + a.id, imported: true }))
}
function hide(ids: string[]) {
  localStorage.setItem(key, JSON.stringify(ids))
  hidden.value = ids
}
function duration(minutes: number) {
  if (!minutes) return t('Janela sem duração')
  if (minutes === 10080) return t('Semanal')
  return minutes % 60 ? minutes + ' min' : minutes / 60 + ' h'
}
const groups = computed(() => {
  const totals = new Map<string, number>()
  const seen=new Set<string>()
  for (const row of [...visible.value].sort((a,b)=>(b.at??0)-(a.at??0))) {
    if(row.stale || (row.at && props.now-row.at>120000))continue
    const quota = row.quotaId ?? imported.value.find(a=>a.workspaceId && a.workspaceId===row.workspace && a.name===row.name)?.quotaId
    if(quota && seen.has(quota))continue
    if(quota && row.limits?.length)seen.add(quota)
    for (const l of row.limits || []) {
      if (!row.plan || !l.windowDurationMins || (l.resetsAt && l.resetsAt * 1000 <= props.now)) continue
      const label = row.plan + ' · ' + duration(l.windowDurationMins)
      totals.set(label, (totals.get(label) ?? 0) + Math.max(0, 100 - l.usedPercent) / 100)
    }
  }
  return [...totals]
})
let timer: number
let disposed = false
async function poll(op?: Op, sessionId?: string,label?:string) {
  if(disposed || (op && busy.value))return
  clearTimeout(timer)
  busy.value = true
  if (op) pending.value = op
  if(op==='login'){
    verifying.value=false
    copied.value=false
    added.value=cancelling.value=false
    code.value=''
  }
  if (op==='refresh' || op==='sync')lastAttempt=Date.now()
  if(op)error.value = ''
  try {
    const result = await window.desktop!.invoke('profileQuotas', { op, sessionId, label, device:op==='login' && loginMethod.value==='device' })
    if (disposed) return
    if(result.login){
      pending.value='login'
      loginMethod.value=result.device?'device':'desktop'
    }
    verifying.value=!!result.verifying
    code.value=result.code||''
    if (result.busy) {
      timer = window.setTimeout(() => poll(), 1000)
      return
    }
    if(result.added){
      statusFilter.value='all'
      query.value=''
      added.value=true
      loginMethod.value='desktop'
    }
    if (result.added || pending.value === 'sync' || pending.value === 'refresh') {
      await readImports()
      emit('synced')
    }
    rows.value = (result.rows || []).map((row: Row) => {
      const old = rows.value.find(r => r.id === row.id && r.workspace === row.workspace)
      if (row.limits?.length) return { ...row, at: Date.now() }
      if (!old?.at) return row
      return { ...row, stale:row.active || Date.now()-old.at>120000, plan: old.plan, limits: old.limits, at: old.at }
    })
    if(pending.value==='refresh' || pending.value==='sync') lastRead.value=Date.now()
    busy.value = false
    emit('identity', rows.value.find(r => r.active)?.name ?? '')
    pending.value = undefined
    schedule()
  } catch (e) {
    busy.value = false
    if(pending.value==='login'){
      code.value=''
    }
    error.value = e instanceof Error ? translatedError(e.message) : t('Falha ao consultar contas.')
    if (pending.value === 'sync' || pending.value === 'refresh') {
      await readImports().catch(() => {})
      emit('synced')
      emit('failure', e)
    }
    pending.value = undefined
    if (!disposed) schedule()
  }
}
const lastRead=ref(0)
let lastAttempt=0
function schedule() {
  clearTimeout(timer)
  if(!disposed)timer=window.setTimeout(autoRefresh,5000)
}
function autoRefresh(){
  if(disposed||busy.value)return
  const time=Date.now()
  const due=visible.value.some(r=>!r.stale && r.limits?.some(l=>l.resetsAt && l.resetsAt*1000<=time && l.resetsAt*1000>lastAttempt))
  if(!document.hidden && (props.visiblePage||props.dashboard) && time-lastAttempt>15000 &&
      (due || time-lastRead.value>60000) && (props.visiblePage || props.catalog.accounts.length)){
    void poll('refresh')
  }else schedule()
}
watch(()=>[props.visiblePage,props.dashboard],autoRefresh)
defineExpose({
  showFilter(key:string){statusFilter.value=key;query.value=''},
  busy, syncing: computed(() => busy.value && pending.value === 'sync'),
  sync: () => poll('sync'),
  refreshClient: () => { rows.value = []; return poll('list') },
})
onMounted(() => { document.addEventListener('visibilitychange',autoRefresh); void readImports().catch(() => { error.value = t('Falha ao ler perfis importados.') }); void poll(props.visiblePage?'refresh':'list') })
onUnmounted(() => {
  document.removeEventListener('visibilitychange',autoRefresh)
  disposed = true
  clearTimeout(timer)
})
</script>

<template>
  <div class="quotas">
    <section class="card data-panel">
      <div class="tools">
        <h2>{{ t('Contas do Codex') }} <span class="counter">{{visible.length}}</span></h2>
        <button class="outline" :disabled="busy" @click="poll('refresh')"><RefreshCw :class="{spin:busy}"/>{{ t('Atualizar') }}</button>
        <Failover ref="orderPanel" v-if="visiblePage" :catalog="liveCatalog" @order="(ids,pins)=>{priority=ids;preferred=pins}"/>
        <div class="login-actions">
          <VSelect compact v-model="loginMethod" :aria-label="t('Método de login')" :disabled="busy">
            <option value="desktop">{{t('Aplicativo oficial')}}</option>
            <option value="device">{{t('Código do dispositivo')}}</option>
          </VSelect>
          <button class="primary" :disabled="busy" @click="edit()"><Plus/>{{ t('Adicionar conta') }}</button>
        </div>
      </div>
      <div class="tools filters">
        <label class="lookup"><Search/><input :aria-label="t('Filtrar contas')" v-model="query" :placeholder="t('Buscar conta ou plano')"/></label>
        <VSelect v-model="statusFilter" :aria-label="t('Filtrar saldo')">
          <option value="all">{{t('Todos os saldos')}}</option>
          <option value="available">{{t('Com saldo')}}</option>
          <option value="low">{{t('Saldo baixo')}}</option>
          <option value="empty">{{t('Esgotados')}}</option>
          <option value="unknown">{{t('Sem leitura')}}</option>
          <option value="shared">{{t('Cota compartilhada')}}</option>
        </VSelect>
        <VSelect :aria-label="t('Ordenar visualização')" v-model="sort">
          <option value="priority">{{ t('Prioridade') }}</option><option value="balance">{{ t('Maior saldo') }}</option><option value="name">{{ t('Nome') }}</option><option value="recent">{{ t('Leitura recente') }}</option>
        </VSelect>
        <small role="status">{{busy ? pending==='login'?(verifying?t('Confirmando conta…'):loginMethod==='desktop'?t('Entre na nova janela do ChatGPT.'):code?t('Insira o código em auth.openai.com/codex/device'):t('Gerando código…')):t('Consultando cotas…') : lastRead?t('Atualizado às')+' '+clock(lastRead)+' '+t('· a cada minuto'):t('Atualização automática')}}</small>
      </div>
      <div v-if="pending==='login' && !verifying" class="tools sign-in">
        <span v-if="loginMethod==='desktop'">{{t('Se o navegador pedir, permita abrir o aplicativo. Mantenha a nova janela aberta até a confirmação.')}}</span>
        <template v-else-if="code">
          <strong>{{ t('Código do dispositivo') }} <code>{{code}}</code></strong>
          <button class="outline" @click="copyCode">{{ copied?t('Copiado'):t('Copiar código') }}</button>
          <button class="primary" @click="openDevice">{{ t('Abrir navegador') }}</button>
        </template>
        <button class="outline" :disabled="cancelling" @click="cancelLogin">{{ t('Cancelar') }}</button>
      </div>
      <p v-else-if="added" role="status">{{ t('Conta adicionada. A sessão atual foi mantida.') }}</p>
      <p v-if="error" role="alert">{{error}}</p>
      <button v-if="sort!=='priority' && movable.length>1" class="link restore-order" @click="sort='priority'">{{t('Voltar à prioridade para reordenar')}}</button>
      <article v-for="row in display" :key="row.id" class="quota-row" :data-profile="row.key"
        :class="{sortable:enabled && row.key, lifted:drag?.active && row.key===drag.id,
          before:drag?.active && drag.over===row.key && position(row)<priority.indexOf(drag.id)+1,
          after:drag?.active && drag.over===row.key && position(row)>priority.indexOf(drag.id)+1}"
        @pointerdown="begin($event,row)" @pointermove="move" @pointerup="drop"
        @pointercancel="resetDrag" @lostpointercapture.self="resetDrag">
        <div class="person">
          <button v-if="row.key && sort==='priority' && movable.length>1 && orderPanel?.loaded" :aria-disabled="!enabled" class="grip" :title="t('Arraste para alterar a prioridade ou use as setas')"
            :aria-label="t('Mover')+' '+labelOf(row)"
            @keydown.up.prevent="reorder(row.key,movable.indexOf(row.key)-1)"
            @keydown.down.prevent="reorder(row.key,movable.indexOf(row.key)+1)">
            <GripVertical :size="15"/>{{position(row)}}
          </button>
          <span v-else class="rank" :title="t('Prioridade de consumo')">{{position(row)||'–'}}</span>
          <div class="details">
            <div class="roles">
              <b><AccountName :id="row.key" :label="row.label" :name="row.name"/></b>
              <button v-if="row.key && position(row) && orderPanel?.loaded" class="preference" :disabled="!orderPanel.ready" :aria-pressed="preferred.includes(row.key)" :aria-label="t('Preferida')+' '+labelOf(row)" @click="togglePreferred(row.key)">{{preferred.includes(row.key)?t('Preferida'):t('Auto')}}</button>
              <span v-if="ready && row.key && routes?.client===row.key">{{ t('Cliente') }}</span>
              <span v-if="row.key && online.includes(row.key)" class="serv">{{ t('Servidor') }}</span>
              <span v-else-if="row.key && !server && ready && last?.profile===row.key">{{ t('Último envio') }}</span>
              <span v-if="row.active">{{ t('Sessão ativa') }}</span>
              <span v-if="row.quotaId && visible.some(a=>a.id!==row.id && a.quotaId===row.quotaId)">{{ t('Cota compartilhada') }}</span>
            </div>
            <small class="meta">
              <span>{{row.workspaceId||row.workspace?workspaceLabel({...row,connected:true,workspaceId:row.workspaceId||row.workspace||undefined}):row.plan||t('Sem plano')}}{{row.imported?'':' · '+t('Sessão local')}}</span>
              <span v-if="row.key && lastTurn(row.key)">{{t('Último envio')}} · {{lastTurn(row.key)}}</span>
              <span v-if="row.stale">{{t('Desatualizada ·')}} {{row.at?clock(row.at):'—'}}</span>
            </small>
          </div>
        </div>
        <div class="bars">
          <div v-for="(l,i) in row.limits" :key="i" class="meter">
            <div>{{duration(l.windowDurationMins)}} <b>{{expired(l)?t('Vencida'):free(l)+t('% livre')}}</b></div>
            <div class="track"><i :style="{width:(expired(l)?0:free(l))+'%',background:row.stale?'var(--muted)':free(l)<=15?'#d47c2d':i?'#119982':'var(--purple)'}"/></div>
            <small>{{expired(l)?t('Aguardando leitura'):l.resetsAt?t('Renova em')+' '+reset(l):t('Sem previsão')}}</small>
          </div>
          <small v-if="!row.limits?.length">{{row.connected===false?t('Login indisponível'):row.active||row.imported?t('Cota indisponível'):t('Ative para consultar a cota')}}</small>
        </div>
        <div class="row-end">
          <button v-if="row.key" class="icon" :title="t('Renomear conta')" :aria-label="t('Renomear conta')+' · '+labelOf(row)" @click="edit(row)"><Pencil :size="15"/></button>
          <ModelPreferences v-if="visiblePage && row.imported && row.key" :profile="row.key" :name="row.name"/>
          <button v-if="!row.active && (!row.imported || row.session)" class="link" :disabled="busy || ready" @click="poll('switch',row.session||row.id)">{{ t('Ativar') }}</button>
          <button v-if="row.imported" class="icon unlink" :title="t('Remover conta')" :aria-label="t('Remover conta')+' · '+labelOf(row)" @click="askRemove(row)"><Trash2/></button>
          <button v-else-if="!row.active" class="hide" @click="hide([...hidden,row.id])">{{t('Ocultar sessão local')}}</button>
        </div>
      </article>
      <p v-if="!display.length" class="blank">{{query||statusFilter!=='all'?t('Nenhuma conta encontrada.'):t('Nenhuma conta visível.')}}
        <button v-if="query||statusFilter!=='all'" class="link" @click="query='';statusFilter='all'">{{t('Limpar filtros')}}</button></p>
      <div class="bottom">
        <button class="link" :disabled="busy" @click="poll('sync')">{{t('Sincronizar perfis')}}</button>
        <button v-if="hidden.length" class="link" @click="hide([])">{{ t('Mostrar sessões ocultas') }}</button>
      </div>
    </section>
    <dialog v-if="visiblePage" ref="editor" class="card removal" aria-labelledby="name-heading">
      <h2 id="name-heading">{{editing?t('Renomear conta'):t('Adicionar conta')}}</h2>
      <label class="alias">{{t('Nome da conta')}}<input v-model="alias" :placeholder="t('Ex. Trabalho')" autofocus maxlength="48" @keydown.enter.prevent="!saving && !busy && submitName()"/></label>
      <p v-if="nameError" role="alert">{{nameError}}</p>
      <div class="actions">
        <button class="outline" :disabled="saving" @click="editor?.close()">{{t('Cancelar')}}</button>
        <button class="primary" :disabled="saving||busy||!alias.trim()" @click="submitName">{{editing?t('Salvar'):t('Adicionar conta')}}</button>
      </div>
    </dialog>
    <dialog v-if="visiblePage" ref="confirmDialog" class="card removal" aria-labelledby="remove-heading" @cancel="removing && $event.preventDefault()">
      <div class="between"><h2 id="remove-heading">{{t('Remover conta')}}</h2>
        <button class="icon" :aria-label="t('Fechar')" :disabled="removing" @click="confirmDialog?.close()"><X/></button>
      </div>
      <strong><AccountName :id="target?.key" :name="target?.name"/></strong>
      <p>{{t('A conta sai do Gateway, das prioridades e do aquecimento. O login e os chats permanecem no Codex.')}}</p>
      <p v-if="target?.key===baseProfile" role="alert">{{t('Troque o perfil base antes de removê-lo.')}}</p>
      <p v-else-if="ready" role="alert">{{t('Feche o Desktop antes de remover a conta.')}}</p>
      <p v-else-if="removalError" role="alert">{{removalError}}</p>
      <div class="actions">
        <button class="outline" :disabled="removing" @click="confirmDialog?.close()">{{t('Cancelar')}}</button>
        <button class="primary danger" :disabled="busy||ready||removing||target?.key===baseProfile" @click="remove">{{t('Remover do Gateway')}}</button>
      </div>
    </dialog>
    <section class="card totals" v-if="groups.length"><h2>{{ t('Cotas livres equivalentes') }}</h2>
      <span v-for="[label,total] in groups" :key="label">{{label}} · <b>{{total.toLocaleString(locale,{maximumFractionDigits:2})}}</b></span>
    </section>
  </div>
</template>
<style scoped>
.grip{display:inline-flex;align-items:center;justify-content:center;gap:2px;min-width:36px;height:32px;padding:0 5px 0 2px;border-radius:8px;touch-action:none;background:#7959eb13;color:var(--purple);font-weight:650}
.sortable,.grip{cursor:grab;user-select:none;-webkit-user-select:none}
.grip:hover,.grip:focus-visible{background:#7959eb27;outline:1px solid var(--purple)}
.quota-row.lifted{cursor:grabbing;background:#7959eb14;opacity:.68}
.quota-row.before{box-shadow:inset 0 3px var(--purple)}
.quota-row.after{box-shadow:inset 0 -3px var(--purple)}
.restore-order{margin:0 18px 12px}

.alias{display:grid;gap:9px;font-weight:600;margin:20px 0}.alias input{border:1px solid var(--line);background:var(--soft);color:inherit;border-radius:10px;padding:10px;width:100%}.login-actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px;max-width:100%}.sign-in{flex-wrap:wrap}.sign-in code{-webkit-user-select:all;user-select:all;font-size:16px;letter-spacing:1px;color:var(--purple)}
.quotas{margin-bottom:22px;font-size:13px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;container-type:inline-size}
.person,.roles,.bottom,.totals,.bars{display:flex;align-items:center;gap:12px}
small,.hide{color:var(--muted)}small{display:block;margin-top:5px}
.quotas .filters{padding-top:0}.filters small{margin-left:auto}
.removal{width:min(430px,92vw);padding:24px;margin:auto;color:inherit}.removal::backdrop{background:#17152d70}
.removal strong{display:block;margin-top:20px}.removal p{margin:16px 0;color:var(--muted);line-height:1.55}
.removal .actions{justify-content:flex-end;gap:10px;flex-wrap:wrap}.removal .danger{background:#bf304c;color:white}
.removal [role=alert]{padding:0;color:#cc3b50}
.unlink{color:var(--muted)}.unlink:hover{color:#ca3653;background:#ce354415}
.row-end .icon svg{width:16px;height:16px}
.quota-row{display:grid;grid-template-columns:minmax(195px,1fr) minmax(260px,1.12fr) 136px;align-items:center;gap:16px;padding:10px 18px;border-top:1px solid var(--line)}
.quota-row:hover{background:var(--soft)}.rank{min-width:30px;text-align:center;background:#7959eb13;color:var(--purple);border-radius:9px;padding:6px 4px;font-weight:650}
.roles,.bottom,.totals,.row-end{flex-wrap:wrap}.person,.details,.bars,.meter{min-width:0}
.roles{gap:4px 6px}.roles>b{margin-right:2px}
.meta{display:flex;flex-wrap:wrap;gap:2px 8px}
.meta>span+span{border-left:1px solid var(--line);padding-left:8px}
.quota-row small{margin-top:3px}
.preference{font-size:11px;border-radius:5px;padding:3px 6px;background:var(--soft);color:inherit;border:1px solid var(--line)}.preference[aria-pressed=true]{background:var(--purple);color:white}
.roles>span{font-size:11px;border-radius:5px;padding:3px 6px;background:#7654ec15;color:var(--purple)}.roles .serv{background:#0d9d8421;color:#119477}
.bars{gap:22px}.meter{flex:1;font-size:12px}.meter>div:first-child{display:flex;justify-content:space-between;gap:6px}.track{height:6px;border-radius:6px;background:var(--line);margin-top:4px;overflow:hidden}.track i{display:block;height:100%;border-radius:inherit}
small,.hide{font-size:11px}.hide:hover{color:var(--purple);text-decoration:underline}.row-end{text-align:right;display:flex;gap:7px;justify-content:flex-end;align-items:center}
.bottom,.totals{padding:16px 20px}.bottom{border-top:1px solid var(--line);justify-content:space-between}.totals span{padding:8px;background:var(--soft);border-radius:8px}
[role=alert]{padding:12px 20px;color:#c54656}
@container(max-width:760px){
  .quota-row{grid-template-columns:minmax(0,1fr) auto;gap:9px 6px;padding:11px 14px}
  .row-end{grid-column:2;grid-row:1;gap:2px;max-width:120px}
  .bars{grid-column:1/-1;gap:18px}
  .person{gap:8px}.filters small{margin-left:0}
  .row-end :deep(button.icon){min-width:34px;width:34px;height:34px;padding:5px}
}
@container(max-width:430px){
  .quota-row{padding:10px 12px}.bars{gap:14px}
  .meter>div:first-child{flex-wrap:wrap;gap:2px}
  .rank{min-width:22px;padding:5px 3px}
  .tools{gap:8px}
}
@container(max-width:300px){
  .quota-row{grid-template-columns:1fr}
  .row-end{grid-area:auto;max-width:none}
  .bars{flex-direction:column;align-items:stretch;gap:8px}
}
</style>
