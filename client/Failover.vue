<script setup lang="ts">
import VSelect from './VSelect.vue'
import { t, translatedError } from './i18n'

import {computed,onMounted,ref,watch} from 'vue'
import {ArrowUpDown,X} from '@lucide/vue'
import {ordered,type Catalog} from './catalog'
import PriorityList from './PriorityList.vue'
const props=defineProps<{catalog:Catalog}>()
const emit=defineEmits<{order:[ids:string[],preferred:string[]]}>()
const scope=ref('*'),status=ref(''),ready=ref(false)
const loaded=ref(false)
const editor=ref<HTMLDialogElement>()
const rules=ref<Record<string,string[]>>({})
const draft=ref<string[]>([])
const remote=ref<{name:string;path:string}[]>([])
const projects=computed(()=>{
  const roots=new Map(props.catalog.projects.map(p=>[p.name,[...p.roots]]))
  for(const p of remote.value){
    const paths=roots.get(p.name)??[]
    if(!paths.includes(p.path))paths.push(p.path)
    roots.set(p.name,paths)
  }
  return Array.from(roots,([name,roots])=>({name,roots}))
})
function preferred(key:string){
  return rules.value[key] ?? rules.value['*'] ?? []
}
watch(()=>[props.catalog.accounts,rules.value],()=>{
  const pins=preferred('*')
  emit('order',ordered(props.catalog.accounts,pins).map(a=>a.id),pins)
},{immediate:true})
async function openOrder(){
  try{
    const rows=await window.desktop!.invoke('failoverProjects')
    remote.value=Array.isArray(rows)?rows:[]
  }catch{remote.value=[]}
  edit('*')
}
function edit(key:string){
  scope.value=key
  draft.value=[...preferred(key)]
  status.value=''
  if(!editor.value?.open)editor.value?.showModal()
}
async function sync(save=false,reset=false){
  ready.value=false
  try{
    const next={...rules.value}
    if(reset)delete next[scope.value]
    else if(save)next[scope.value]=draft.value
    const raw=await window.desktop!.invoke('failover',save?{rules:next}:{})||{}
    const normalized:Record<string,string[]>={}
    for(const field of Object.keys(raw)){
      const key=field.replace(/^prefer:/,'')
      if(key==='*'||key==='unassigned'||key.startsWith('project:')){
        const ids=[...(raw['prefer:'+key]||[]),...(raw[key]||[])]
        normalized[key]=[...new Set<string>(ids)].filter(id=>props.catalog.accounts.some(a=>a.id===id))
      }
    }
    rules.value=normalized
    loaded.value=true
    if(save)editor.value?.close()
    status.value=save?t('Ordem salva para o próximo envio.'):''
  }catch(e){status.value=translatedError(e instanceof Error?e.message:String(e))}finally{ready.value=true}
}
function saveDefault(ids:string[]){
  if(!ready.value || !loaded.value || editor.value?.open)return
  scope.value='*'
  draft.value=ids
  status.value=''
  return sync(true)
}
defineExpose({ready,loaded,saveDefault})
onMounted(()=>sync())
</script>
<template>
  <button class="outline" :disabled="!ready || !catalog.accounts.length" @click="openOrder"><ArrowUpDown/>{{ t('Ordenar perfis') }}</button>
  <small v-if="status && !editor?.open" role="status">{{status}}</small>
  <dialog ref="editor" class="card settings quota-transfer" aria-labelledby="rule-title">
    <div class="between"><h2 id="rule-title">{{scope==='*'?t('Ordem padrão'):scope==='unassigned'?t('Sem projeto'):scope.slice(8)}}</h2><button class="icon" :aria-label="t('Fechar')" @click="editor?.close()"><X/></button></div>
    <label>{{ t('Aplicar ordem a') }} <VSelect :aria-label="t('Aplicar ordem a')" :model-value="scope" @change="edit(($event.target as HTMLSelectElement).value)">
      <option value="*">{{ t('Todos os projetos · padrão') }}</option><option value="unassigned">{{ t('Sem projeto') }}</option>
      <option v-for="p in projects" :key="p.name" :value="'project:'+p.name">{{p.name}}{{rules['project:'+p.name]?' '+t('· personalizada'):''}}</option>
    </VSelect></label>
    <p v-if="scope.startsWith('project:')">{{projects.find(p=>'project:'+p.name===scope)?.roots.join(' · ')}}</p>
    <p>{{ t('As preferidas são usadas primeiro, na ordem escolhida. As demais alternam pela maior cota semanal livre. Em caso de empate, quem está há mais tempo sem uso vem primeiro. A troca pode copiar o histórico entre contas.') }}</p>
    <button class="outline" :disabled="!draft.length" @click="draft=[]">{{t('Todas no automático')}}</button>
    <PriorityList v-model="draft" :accounts="catalog.accounts"/>
    <div class="between"><button v-if="scope!=='*'" class="outline" :disabled="!ready" @click="sync(true,true)">{{t('Usar ordem padrão')}}</button>
    <button class="primary" :disabled="!ready" @click="sync(true)">{{ t('Salvar ordem') }}</button></div>
    <p role="status">{{status}}</p>
  </dialog>
</template>
<style scoped>
.quota-transfer{width:min(780px,94vw);margin:auto;max-height:90vh;overflow:auto;color:inherit}
.quota-transfer::backdrop{background:#15142d70}.quota-transfer:not([open]){display:none}
</style>
