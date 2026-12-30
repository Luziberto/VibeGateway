<script setup lang="ts">
import {onMounted, reactive, ref} from 'vue'
import {Blocks, Plus, RefreshCw} from '@lucide/vue'
import catalog from '../shared/providers.json'
import {t} from './i18n'
import VSelect from './VSelect.vue'

type Provider = keyof typeof catalog
const defaults = () => ({
  provider:'ollama-local' as Provider, url:'', model:'', root:'', label:'', group:'',
  protocol:'chat', client:'Orca', rpm:0, daily:0, secret:''
})
type Account = Omit<ReturnType<typeof defaults>, 'secret'> & {
  id:string, enabled:boolean, usage:{count:number, until?:number}
}
const form = reactive(defaults())
const accounts = ref<Account[]>([])
const models = ref<Record<string,string[]>>({})
const busy = ref(false), error = ref(''), removeId = ref(''), adding = ref(false)
const now = ref(Date.now())
async function chooseFolder(){
  const folder = await window.desktop!.invoke('providerFolder')
  if(folder)form.root=folder
}
async function request(op:string, id?:string, model?:string) {
  if(busy.value)return
  busy.value=true
  error.value=''
  try {
    const data = op==='add' ? {...form, op} : {op,id,model}
    const result = await window.desktop!.invoke('providers',data)
    if(result?.error)throw new Error(result.error)
    if(result?.rows)accounts.value=result.rows
    if(id && result?.models)models.value[id]=result.models
    if(op==='add'){
      Object.assign(form,defaults())
      adding.value=false
    }
    removeId.value=''
    now.value=Date.now()
  } catch(e) {
    error.value=e instanceof Error?e.message:String(e)
  } finally {
    if(op==='add')form.secret=''
    busy.value=false
  }
}
onMounted(()=>void request('list'))
</script>

<template>
  <section class="card settings client-settings providers">
    <div class="provider-intro">
      <div>
        <h2><Blocks/>{{t('Provedores de IA')}}</h2>
        <p>{{t('Ao ativar, novos chats desta pasta usam as contas externas na ordem abaixo. O histórico, o código e os resultados de ferramentas podem ser enviados a qualquer conta ativa da mesma pasta e cliente. Pode haver cobrança.')}}</p>
      </div>
      <div class="provider-actions">
          <button :class="adding?'outline':'primary'" :disabled="busy" @click="adding=!adding;form.secret=''"><Plus v-if="!adding" :size="16"/>{{adding?t('Cancelar'):t('Adicionar provedor')}}</button>
          <button class="outline" :disabled="busy" @click="request('list')"><RefreshCw :size="15"/>{{t('Atualizar')}}</button>
      </div>
    </div>
    <form v-if="adding" class="fields" @submit.prevent="request('add')">
      <label>{{t('Provedor')}}
        <VSelect v-model="form.provider" @change="form.secret='';form.url='';form.model=''">
          <option v-for="([name],id) in catalog" :key="id" :value="id">{{name}}</option>
        </VSelect>
      </label>
      <label>{{t('Cliente')}}<VSelect v-model="form.client"><option>Orca</option><option value="Desktop">Codex Desktop</option></VSelect></label>
      <label class="wide">API URL
        <input v-if="form.provider==='custom'" v-model.trim="form.url" required type="url" placeholder="https://example.org/v1" @input="form.secret=''"/>
        <input v-else readonly :value="catalog[form.provider][1]"/>
      </label>
      <label class="wide">{{t('Pasta exata do projeto')}}<input v-model.trim="form.root" required placeholder="/home/user/project"/>
        <button type="button" class="outline" @click="chooseFolder">{{t('Escolher pasta')}}</button></label>
      <label>{{t('Nome da conta')}}<input v-model.trim="form.label" required maxlength="80"/></label>
      <label>{{t('Grupo de cota')}}<input v-model.trim="form.group" required maxlength="80"/></label>
      <p class="wide">{{t('Use o mesmo grupo para chaves que compartilham saldo. Cada grupo atende um turno por vez.')}}</p>
      <label>{{t('Modelo')}}<input v-model.trim="form.model" required placeholder="model-id"/></label>
      <label>API<VSelect v-model="form.protocol"><option value="chat">Chat Completions</option><option value="responses">Responses</option></VSelect></label>
      <label>{{t('Requisições por minuto')}}<input v-model.number="form.rpm" type="number" min="0" required/></label>
      <label>{{t('Requisições por dia')}}<input v-model.number="form.daily" type="number" min="0" required/></label>
      <p class="wide">{{t('Zero desativa o limite local. O contador diário reinicia à meia-noite UTC.')}}</p>
      <label class="wide">{{t('Chave de API')}}<input v-model="form.secret" autocomplete="new-password" type="password" :required="!['custom','ollama-local'].includes(form.provider)"/></label>
      <p class="wide">{{t('A chave fica no chaveiro do Linux. APIs locais podem ser usadas sem chave.')}}</p>
      <button class="primary wide" :disabled="busy">{{t('Salvar desativado')}}</button>
    </form>
    <article v-for="(a,i) in accounts" :key="a.id">
      <strong>{{a.label}} · {{catalog[a.provider][0]}} / {{a.model}}</strong>
      <p>{{a.client}} · {{a.root}} · {{a.protocol}}</p>
      <p>{{a.url}}</p>
      <p>{{t('Grupo de cota')}} · {{a.group}} · {{a.usage.count}} / {{a.daily||'∞'}} {{t('hoje')}} · {{a.rpm||'∞'}} RPM</p>
      <p v-if="a.usage.until && a.usage.until*1000>now">{{t('Em espera até')}} {{new Date(a.usage.until*1000).toLocaleTimeString()}}</p>
      <div class="provider-actions">
        <button :class="a.enabled?'primary':'outline'" :aria-pressed="a.enabled" :disabled="busy" @click="request('toggle',a.id)">{{a.enabled?t('Desativar'):t('Ativar')}}</button>
        <button class="outline" :disabled="busy||!i" @click="request('up',a.id)">↑ {{t('Prioridade')}}</button>
        <button class="outline" :disabled="busy" @click="request('models',a.id)">{{t('Consultar modelos')}}</button>
        <button class="outline" :disabled="busy" @click="removeId===a.id?request('remove',a.id):removeId=a.id">{{removeId===a.id?t('Confirmar remoção'):t('Remover')}}</button>
        <button v-if="removeId===a.id" class="outline" @click="removeId=''">{{t('Cancelar')}}</button>
      </div>
      <label v-if="models[a.id]?.length">{{t('Modelo')}}
        <VSelect :model-value="a.model" :disabled="busy" @update:model-value="request('model',a.id,String($event))">
          <option v-for="m in [...new Set([a.model,...models[a.id]])]" :key="m">{{m}}</option>
        </VSelect>
      </label>
      <p v-else-if="models[a.id]">{{t('Nenhum modelo encontrado.')}}</p>
    </article>
    <p v-if="error" role="alert">{{error}}</p>
  </section>
</template>

<style scoped>
.providers{min-width:0;container-type:inline-size}
.provider-intro{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}
.provider-intro>div:first-child{flex:1 1 420px;min-width:0}
.providers :is(p,strong){overflow-wrap:anywhere}
.provider-intro p{margin-bottom:0}
.providers p{margin:6px 0;line-height:1.5}
.providers .fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 18px;padding:18px 0 0;margin:18px 0 0;background:none;border:0;border-top:1px solid var(--line);border-radius:0;box-shadow:none}
.fields .primary{justify-self:start;padding:0 16px;margin:0}
.fields p{margin:0}
@container (max-width:520px){.providers .fields{grid-template-columns:minmax(0,1fr)}}
.fields .wide{grid-column:1/-1}
.providers label{display:grid;gap:6px;min-width:0;font-size:13px}
.providers input{box-sizing:border-box;width:100%;padding:9px 12px;background:transparent;border:1px solid var(--line);border-radius:10px;font:inherit;color:inherit}
.provider-actions{display:flex;flex-wrap:wrap;gap:8px;max-width:100%}
article .provider-actions{margin:12px 0}
.providers .provider-actions button{display:inline-flex;align-items:center;justify-content:center;gap:7px;margin:0;font-size:13px;width:auto;min-width:max-content;white-space:nowrap;height:auto;padding:10px 14px}
.providers .provider-actions svg{flex:none}
article{border-top:1px solid var(--line);padding-top:14px;margin-top:14px;font-size:14px}
[role=alert]{color:var(--red,#bf3232)}
</style>
