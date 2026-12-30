<script setup lang="ts">
import {ref,onUnmounted} from 'vue'
import {t} from './i18n'
const labels={rounds:'Rodadas',turns:'Turnos',minutes:'Minutos',parallel:'Paralelismo',cycles:'Ciclos',interval:'Intervalo em minutos'} as const
const modes={auto:'Automático',individual:'Individual',workers:'Workers',squads:'Squads',bots:'Bots'} as const
const initial=()=>({strategy:'auto',rounds:3,turns:30,minutes:60,parallel:2,cycles:1,interval:0,
  names:{} as Record<string,string>,model:'gpt-6-luna',effort:'medium',check:[] as string[]})
type Goal={id:string,objective:string,status:string,stage:string[],round:number,turns:number,limit:number,accounts:number,
  roles:string[],pending:string[],cycle:number,cycles:number,error?:string,next?:number,deadline:number,memory:Record<string,string>,
  history:{role:string,account:string,status:string,end:number}[]}
const root=ref(''),policy=ref(initial()),check=ref('[]'),objective=ref(''),notice=ref(''),error=ref(''),busy=ref(false)
const runs=ref<{id:string,objective:string,status:string,workers:number,squads:string[],accounts:string[],result:string}[]>([])
const goals=ref<Goal[]>([]),bots=ref<{name:string,paused:boolean}[]>([]),catalog=ref<Record<string,string>>({}),notes=ref<Record<string,string>>({})
const expanded=ref(false),loaded=ref(false)
async function call(op:string,id?:string,refresh=false){
  if(busy.value||!root.value)return
  busy.value=true
  if(!refresh){error.value='';notice.value=''}
  try{
    const data:any={op,root:root.value,id,objective:objective.value,text:notes.value[id||'']}
    if(op==='configure'){
      const names=Object.fromEntries(Object.entries(policy.value.names).filter(([,name])=>name))
      data.policy={...policy.value,names,check:JSON.parse(check.value)}
    }
    const result=await window.desktop!.invoke('orcaGoals',data)
    if(op==='catalog'){bots.value=result;return}
    if(op==='preview'){notice.value=t(modes[result.mode as keyof typeof modes])+(result.maximum?' · '+result.maximum:'');return}
    if(!result?.goals)throw new Error(t('Atualize a integração'))
    if(!refresh && (op==='dashboard'||op==='configure')){
      policy.value=result.policy||initial()
      check.value=JSON.stringify(policy.value.check)
      catalog.value=result.catalog
      loaded.value=true
    }
    runs.value=result.runs||[]
    goals.value=result.goals
    if(op==='configure')notice.value=t('Configuração salva')
    if(op==='start')objective.value=''
    if(op==='note'&&id)notes.value[id]=''
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function choose(){
  const path=await window.desktop!.invoke('providerFolder')
  if(!path)return
  root.value=path
  loaded.value=false
  goals.value=[]
  bots.value=[]
  objective.value=''
  await call('dashboard')
}
const timer=window.setInterval(()=>{if(expanded.value&&loaded.value)void call('dashboard',undefined,true)},5000)
onUnmounted(()=>clearInterval(timer))
</script>
<template>
  <details class="goals" @toggle="expanded=($event.target as HTMLDetailsElement).open">
    <summary>{{t('Orquestração')}}</summary>
    <div class="row"><button class="outline" :disabled="busy" @click="choose">{{t('Escolher projeto')}}</button><code>{{root}}</code></div>
    <template v-if="loaded">
      <p>{{t('O modo automático usa o chat para tarefas simples, workers ou squads para trabalho paralelo e bots para objetivos contínuos.')}}</p>
      <details class="config">
        <summary>{{t('Estratégia e limites')}} · {{t(modes[policy.strategy as keyof typeof modes])}}</summary>
        <div class="grid">
          <label>{{t('Estratégia')}}<select v-model="policy.strategy"><option v-for="(name,key) in modes" :key="key" :value="key">{{t(name)}}</option></select></label>
          <label v-for="(name,key) in labels" :key="key">{{t(name)}}<input v-model.number="policy[key]" type="number" :min="key==='interval'?0:1" :max="key==='parallel'?2:undefined"/></label>
          <label>{{t('Modelo do worker')}}<input v-model.trim="policy.model"/></label>
          <label>{{t('Esforço')}}<input v-model.trim="policy.effort"/></label>
        </div>
        <label>{{t('Comando de aceite em JSON')}}<input v-model="check" spellcheck="false" placeholder='["npm","test"]'/></label>
        <p>{{t('O comando roda na sua máquina a cada rodada. Use apenas projetos e testes confiáveis. Os limites valem para todos os ciclos.')}}</p>
        <details><summary>{{t('Bots do Orca')}}</summary>
          <p>{{t('Deixe os campos vazios para detectar bots VG. Para personalizar, informe coord e review e os demais papéis desejados.')}}</p>
          <button class="outline" :disabled="busy" @click="call('catalog')">{{t('Consultar bots')}}</button>
          <div class="grid"><label v-for="(name,key) in catalog" :key="key">{{key}}<input v-model.trim="policy.names[key]" :placeholder="name" list="vg-bots"/></label></div>
          <datalist id="vg-bots"><option v-for="bot in bots" :key="bot.name" :disabled="bot.paused" :value="bot.name"/></datalist>
        </details>
        <button class="outline" :disabled="busy" @click="call('configure')">{{t('Salvar estratégia')}}</button>
      </details>
      <textarea v-model="objective" :placeholder="t('Objetivo do projeto')" @input="notice=''"/>
      <div class="row">
        <button class="outline" :disabled="busy||!objective.trim()" @click="call('preview')">{{t('Prever modo no Orca')}}</button>
        <button class="outline" :disabled="busy||!objective.trim()" @click="call('start')">{{t('Iniciar com bots')}}</button>
      </div>
      <p role="status" v-if="notice">{{notice}}</p>
      <details v-for="run in runs" :key="run.id" class="entry">
        <summary>{{run.status}} · {{run.squads.length?t('Squads'):t('Workers')}} · {{run.objective.slice(0,90)}}</summary>
        <p>{{run.squads.join(' · ')}} · {{t('Workers')}} {{run.workers}}</p>
        <code>{{t('Contas usadas')}} · {{run.accounts.join(' · ')}}</code>
        <p>{{run.result}}</p>
      </details>
      <details v-for="g in goals" :key="g.id" class="entry">
        <summary>{{g.status}} · {{g.objective.slice(0,100)}}</summary>
        <code>{{g.id}}</code><p>{{g.objective}}</p>
        <p>{{t('Ciclos')}} {{g.cycle}}/{{g.cycles}} · {{t('Rodadas')}} {{g.round}} · {{t('Turnos')}} {{g.turns}}/{{g.limit}} · {{t('Contas usadas')}} {{g.accounts}}</p>
        <p>{{g.roles.join(' · ')}}</p>
        <p v-if="g.status==='running'">{{g.next?new Date(g.next*1000).toLocaleString():(g.pending.length?g.pending:g.stage).join(' + ')}}</p>
        <p v-if="g.error" role="alert">{{g.error}}</p>
        <div v-if="['running','queued','paused','blocked'].includes(g.status)" class="row">
          <button class="outline" :disabled="busy" @click="call(['running','queued'].includes(g.status)?'pause':'resume',g.id)">{{['running','queued'].includes(g.status)?t('Pausar'):t('Retomar')}}</button>
          <input v-model="notes[g.id]" :placeholder="t('Orientação adicional')"/>
          <button class="outline" :disabled="busy||!notes[g.id]?.trim()" @click="call('note',g.id)">{{t('Enviar orientação')}}</button>
        </div>
        <details><summary>{{t('Memória e histórico')}}</summary>
          <p v-for="(text,key) in g.memory" :key="key"><b>{{key}}</b> · {{text}}</p>
          <code v-for="h in g.history" :key="h.end">{{new Date(h.end*1000).toLocaleString()}} · {{h.role}} · {{h.account}} · {{h.status}}</code>
        </details>
      </details>
    </template>
    <p v-if="error" role="alert">{{error}}</p>
  </details>
</template>
<style scoped>
.goals,.entry{border-top:1px solid var(--line);padding-top:8px;margin-top:12px;overflow-wrap:anywhere;font-size:13px}
summary{cursor:pointer;color:var(--purple);margin:8px 0}
.row{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0}
.row input{flex:1 1 150px}
.row button,.config button{width:auto;min-width:max-content;white-space:nowrap;padding:8px 12px;height:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(160px,100%),1fr));gap:8px;margin:10px 0}
input,select,textarea{box-sizing:border-box;width:100%;min-width:0;font:inherit;color:inherit;background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:9px;margin:4px 0}
textarea{min-height:70px;resize:vertical}code{display:block;user-select:text;white-space:pre-wrap}p{white-space:pre-wrap;margin:8px 0}
</style>
