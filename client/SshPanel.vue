<script setup lang="ts">
import AccountName from './AccountName.vue'
import { t, locale, translatedError } from './i18n'

import { inject, type Ref, computed, onMounted, onUnmounted, ref } from 'vue'
import PriorityList from './PriorityList.vue'
import { Check, MonitorUp, RefreshCw, Server, ShieldCheck } from '@lucide/vue'
import { type Catalog,clientStatus, workspaceLabel, ordered, type Account, type Routes } from './catalog'

type State = {
  accounts: Account[]
  projects?: {name:string;roots:string[]}[]
  at?: number
  connected: boolean
  rules: Record<string,string[]>
  routes?: Routes
}
const catalog=inject<Ref<Catalog>|null>('accountCatalog',null)
const change=ref<{source:string;destination:string}>()
const data = ref<State>({accounts:[],connected:false,rules:{}})
const central = ref(false)
try { central.value=localStorage.getItem('vg.ssh.central')==='1' } catch {}
let sequence = 0
function switchSource(value:boolean) {
  if (value === central.value || busy.value || opening.value) return
  path.value=''
  central.value=value
  try { localStorage.setItem('vg.ssh.central',value?'1':'0') } catch {}
  dirty.value=false
  order.value=[]
  notice.value=''
  error.value=''
  data.value={accounts:[],connected:false,rules:{}}
  request('status')
}
const order = ref<string[]>([])
const busy = ref(false)
const opening = ref(false)
const error = ref('')
const notice = ref('')
const dirty = ref(false)
let timer = 0, lastScan=0
let disposed = false
let deadline = 0
const client = computed(() => data.value.routes?.client)
const online=computed(()=>data.value.routes?.servers?.map(id=>data.value.routes?.identities[id]||name(id)).join(', '))
const lastRoute = computed(() => Object.entries(data.value.routes?.projects??{}).sort((a,b)=>b[1].at-a[1].at)[0])
const last=computed(()=>lastRoute.value?.[1])
const path=ref('')
const folders=computed(()=>[...new Set([...(data.value.projects??[]).flatMap(p=>p.roots),...Object.keys(data.value.rules).filter(k=>k.startsWith('/'))])])
function chooseFolder(folder:string) {
  path.value=folder
  const rules=data.value.rules
  order.value=ordered(available.value,rules[folder]||rules['*']).map(a=>a.id)
  dirty.value=false
  notice.value=''
}
const rows = computed(() => data.value.accounts.map(a => {
  const local=central.value && catalog?.value.accounts.find(b=>b.id===a.id && b.name===a.name)
  if(local && local.label)a={...a,label:local.label}
  const live = data.value.routes?.usage?.[a.id]
  return live && live.at > (a.at ?? 0) ? {...a,...live} : a
}))
const available=computed(()=>rows.value.filter(a=>a.connected))
const valid=computed(()=>!!order.value.length && (!path.value || path.value.startsWith('/') && path.value!=='/'))
function name(id?:string) {
  return rows.value.find(a=>a.id===id)?.name ?? id ?? '—'
}
function schedule(ms:number) {
  clearTimeout(timer)
  if(!disposed) timer=window.setTimeout(()=>{
    if(document.hidden){schedule(5000);return}
    const refresh=data.value.at && Date.now()-data.value.at>90000 && !dirty.value && !opening.value && Date.now()-lastScan>90000
    request(refresh?'scan':'status')
  },ms)
}
async function request(op:'status'|'scan'|'save'|'check'|'poll', reset=false) {
  if(op==='scan')lastScan=Date.now()
  const current=++sequence
  clearTimeout(timer)
  if(op!=='status') busy.value=true
  if(op==='save'||op==='scan'||op==='check') { error.value=''; notice.value='' }
  try {
    const result=await window.desktop!.invoke('ssh',{op,path:path.value.trim(),order:reset?null:order.value,central:central.value})
    if(disposed||current!==sequence)return
    if(result.busy) {
      busy.value=true
      timer=window.setTimeout(()=>request('poll'),1000)
      return
    }
    if(result.destination) {
      change.value=result.source===result.destination?undefined:result
      notice.value = result.source === result.destination
        ? t('Teste concluído. O primeiro perfil tem saldo e receberia o próximo envio.')
        : t('Troca automática confirmada no teste.')
      busy.value=false
      schedule(5000)
      return
    }
    data.value=result
    if(!dirty.value || op==='save') {
      order.value=ordered(available.value,result.rules[path.value]||result.rules['*']).map(a=>a.id)
      dirty.value=false
    }
    if(op==='save') notice.value=t('Ordem salva para o próximo envio.')
    if(opening.value && result.connected) {
      opening.value=false
      notice.value=t('Desktop conectado ao Debian.')
    } else if(opening.value && Date.now()>deadline) {
      opening.value=false
      error.value=t('O Desktop não confirmou a conexão. Confira o SSH e o login do perfil.')
    }
    busy.value=false
    schedule(opening.value ? 1000 : 5000)
  } catch(e) {
    if(disposed||current!==sequence)return
    busy.value=false
    error.value=translatedError(e instanceof Error?e.message:String(e))
    schedule(10000)
  }
}
async function launch(){
  opening.value=true
  error.value=''
  notice.value=''
  deadline=Date.now()+45000
  try {
    await window.desktop!.invoke('sshDesktop',{central:central.value})
    schedule(1000)
  } catch(e) { opening.value=false; error.value=translatedError(e instanceof Error?e.message:String(e)) }
}
onMounted(()=>request('status'))
onUnmounted(()=>{ disposed=true; clearTimeout(timer) })
</script>
<template>
  <section class="tools source-switch" :aria-label="t('Origem das contas')">
    <button v-for="mode in [false,true]" :key="String(mode)" :class="central===mode?'primary':'outline'" :aria-pressed="central===mode" :disabled="busy||opening" @click="switchSource(mode)">{{mode?t('Contas do VibeGateway'):t('Contas do Debian')}}</button>
  </section>
  <section class="card tools ssh-host">
    <Server/>
    <div><h2>debian-local <span class="status" :class="{active:data.connected}">{{ data.connected?t('Conectado'):t('Janela desconectada') }}</span></h2>
      <p>{{ data.at ? t('Consulta em')+' '+new Date(data.at).toLocaleString(locale) : central?t('Consulte as contas do servidor principal.'):t('Consulte os perfis já autenticados no Debian.') }}</p>
    </div>
    <button class="outline" :disabled="busy||opening" @click="request('scan')"><RefreshCw :class="{spin:busy}"/>{{busy?t('Consultando…'):t('Atualizar cotas')}}</button>
    <button class="primary" :disabled="busy||opening||dirty||!valid" @click="launch"><MonitorUp/>{{ opening?t('Abrindo…'):data.connected?t('Mostrar Desktop SSH'):t('Abrir Desktop via SSH') }}</button>
  </section>
  <p v-if="error" role="alert" class="notice">{{error}}</p>
  <p v-else-if="notice&&!dirty" role="status" class="feedback">{{notice}}<template v-if="change && notice===t('Troca automática confirmada no teste.')"> <AccountName :accounts="rows" :id="change.source"/> → <AccountName :accounts="rows" :id="change.destination"/>{{t('. Nenhuma mensagem enviada.')}}</template></p>
  <p v-if="central" class="ssh-note"><ShieldCheck/>{{ t('Ao testar ou abrir a janela, o Debian recebe em memória o token de acesso da conta usada. A renovação fica no servidor principal. Todos os perfis conectados participam e podem receber o histórico.') }}</p>
  <div class="ssh-identities">
    <section class="card"><p>{{ t('Cliente SSH ·') }} {{clientStatus(data.routes)}}</p><b><AccountName v-if="client" :id="client" :accounts="rows" :name="data.routes?.identities?.[client]"/><template v-else>{{t('Automático')}}</template></b></section>
    <section class="card"><p>{{ t('Servidor ·') }} {{online?t('em uso'):t('último envio')}}</p><b><template v-if="online"><template v-for="(id,i) in data.routes?.servers" :key="id">{{i?', ':''}}<AccountName :id="id" :accounts="rows" :name="data.routes?.identities?.[id]"/></template></template><AccountName v-else-if="last" :id="last.profile" :accounts="rows" :name="last.email"/><template v-else>{{t('Nenhum envio nesta conexão')}}</template></b><small v-if="last && !online">{{lastRoute[0]==='unassigned'?t('Sem projeto'):lastRoute[0]}} · {{workspaceLabel(rows.find(a=>a.id===last.profile))}}</small></section>
  </div>
  <section class="card settings workspace">
    <h2>{{ t('Ordem de prioridade') }}</h2>
    <p>{{ t('A cada envio, o primeiro perfil com saldo assume a conversa. Deixe a pasta em branco para editar a ordem padrão.') }}</p>
    <fieldset :disabled="busy||opening">
      <label>{{ t('Pasta do projeto') }}<input :aria-label="t('Pasta do projeto no Debian')" list="ssh-roots" :placeholder="t('Ordem padrão')" :value="path" @input="chooseFolder(($event.target as HTMLInputElement).value)"/></label>
      <datalist id="ssh-roots"><option v-for="folder in folders" :key="folder" :value="folder"/></datalist>
      <button class="outline" v-if="path" @click="chooseFolder('')">{{ t('Ordem padrão') }}</button>
    </fieldset>
    <button v-for="folder in folders.filter(f=>data.rules[f])" :key="folder" class="link" @click="chooseFolder(folder)">{{folder}}</button>
    <PriorityList v-if="available.length" :accounts="available" v-model="order" @update:model-value="dirty=true"/>
    <p v-else>{{ t('Atualize as cotas para consultar os perfis.') }}</p>
    <p v-if="rows.length>available.length">{{rows.length-available.length}} {{ t('perfil(is) sem login disponível.') }}</p>
    <div class="ssh-save">
      <button class="outline" v-if="path && data.rules[path]" :disabled="busy||opening" @click="request('save',true)">{{ t('Usar ordem padrão') }}</button>
      <button class="outline" :disabled="busy||opening||dirty||!valid" @click="request('check')">{{ t('Testar ordem') }}</button>
      <button class="primary" :disabled="busy||opening||!valid||(!dirty&&!path)" @click="request('save')"><Check/>{{ t('Salvar ordem') }}</button>
    </div>
  </section>
  <p class="ssh-note"><ShieldCheck/>{{ t('Os comandos da janela SSH rodam no Debian. Use caminhos remotos.') }} {{central?t('Esta janela usa um histórico separado dos logins do Debian.'):t('Nenhum login é transferido para este computador.')}}</p>
</template>
<style scoped>
.workspace{margin:16px 0;padding:18px}.workspace fieldset{display:flex;align-items:end;gap:12px;flex-wrap:wrap;border:0;padding:12px 0;min-width:0}
.workspace label{display:grid;gap:6px;flex:1;min-width:min(220px,100%)}.workspace input,.workspace select{width:100%;min-width:0;max-width:100%;text-overflow:ellipsis}
.workspace .link{white-space:normal;overflow-wrap:anywhere;text-align:left}
.source-switch{margin-bottom:14px;display:flex;gap:8px;flex-wrap:wrap}
.ssh-host,.ssh-save,.ssh-note{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.ssh-host>div{margin-right:auto}.ssh-host>svg{color:var(--purple);width:25px;height:25px}
.ssh-identities{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:16px 0}
.ssh-identities section,.ssh-save{padding:18px 20px;overflow-wrap:anywhere}
.ssh-identities p{margin-bottom:6px}.ssh-host p{margin-top:5px}
.ssh-save p{flex:1;min-width:240px}p,.tools>span{font-size:13px;color:var(--muted)}
input[type=checkbox],input[type=radio]{accent-color:var(--purple);width:17px;height:17px;cursor:pointer}
.feedback,.notice{margin-top:12px}.feedback{color:var(--purple)}
td:not(:first-child),th:not(:first-child){text-align:center}
@media(max-width:800px){.ssh-identities{grid-template-columns:1fr}}
</style>
