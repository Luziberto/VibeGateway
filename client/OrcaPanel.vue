<script setup lang="ts">
import {onMounted,onUnmounted,ref} from 'vue'
import {Workflow} from '@lucide/vue'
import GoalPanel from './GoalPanel.vue'
import {t} from './i18n'

const state=ref({installed:false,command:'',reserved:0})
const busy=ref(false),error=ref(''),done=ref(false)
const team = ref({automatic:false,maximum:4,worktrees:true,review:true})
const saved = ref(false), teamError = ref('')
async function settings(save=false){
  try {
    const options=await window.desktop!.invoke('orcaTeam',{save,options:team.value})
    if(options?.maximum)team.value=options
    saved.value=save
    teamError.value=''
  } catch(e){teamError.value=e instanceof Error?e.message:String(e)}
}
let timer:number
async function update(install=false){
  if(busy.value)return
  busy.value=true
  try{
    const result=await window.desktop!.invoke(install?'installOrca':'orcaStatus')
    if(result?.command)state.value=result
    if(install)done.value=true
    error.value=''
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
onMounted(()=>{void settings();void update();timer=window.setInterval(()=>void update(),5000)})
onUnmounted(()=>clearInterval(timer))
</script>
<template>
  <section class="card settings client-settings">
    <h2><Workflow/> Orca IDE</h2>
    <p>{{t('Crie os agentes no Orca. O Gateway distribui as contas e faz a troca quando a cota acaba.')}}</p>
    <details :open="!state.installed || done"><summary>{{t('Configurar integração')}}</summary>
    <template v-if="state.installed">
      <p>{{t('No Orca, cole este caminho em Settings → Agents → Codex → Command e abra um novo chat. Para desligar, restaure o comando anterior.')}}</p>
      <input readonly :aria-label="t('Comando do Orca')" :value="state.command" @focus="($event.target as HTMLInputElement).select()" />

    </template>
    <button class="outline" :disabled="busy" @click="update(true)">{{state.installed?t('Atualizar integração'):t('Instalar integração')}}</button>
    <span v-if="done" role="status">{{t('Comando instalado')}}</span>
    </details>
    <p v-if="state.installed">{{t('Cotas reservadas pelo Orca')}} · {{state.reserved}}</p>
    <details class="team" @input="saved=false">
      <summary>{{t('Equipes de agentes')}}</summary>
      <p>{{t('Em um chat Codex local, envie um dos comandos abaixo. Cada agente usa uma conta exclusiva até o fim da revisão. Reserve mais uma conta para o coordenador.')}}</p>
      <code>/multiagent 2 {{t('Criar a API || Escrever testes')}}</code>
      <code>/multiagent auto {{t('Implementar a busca com filtros e testes')}}</code>
      <label>{{t('Máximo de agentes por tarefa')}} <input type="number" min="2" max="8" v-model.number="team.maximum"/></label>
      <label><input type="checkbox" v-model="team.automatic"/> {{t('Iniciar equipes automaticamente para pedidos de implementação')}}</label>
      <label><input type="checkbox" v-model="team.worktrees"/> {{t('Criar um worktree Git por agente a partir de HEAD')}}</label>
      <label><input type="checkbox" v-model="team.review"/> {{t('Revisar, integrar alterações e testar no chat principal')}}</label>
      <p>{{t('Os chats consomem cotas e podem alterar arquivos. Sem worktrees, todos editam a mesma pasta.')}}</p>
      <button class="outline" :disabled="!Number.isInteger(team.maximum)||team.maximum<2||team.maximum>8" @click="settings(true)">{{t('Salvar equipe')}}</button>
      <span role="status" v-if="saved">{{t('Configuração salva')}}</span>
      <p v-if="teamError" role="alert">{{teamError}}</p>
    </details>
    <GoalPanel/>
    <p v-if="error" role="alert">{{error}}</p>
  </section>
</template>
<style scoped>
summary{cursor:pointer;color:var(--purple);font-size:13px;margin:8px 0}
input{box-sizing:border-box;width:100%;margin:8px 0;padding:9px 12px;background:transparent;border:1px solid var(--line);border-radius:8px;font:inherit;color:inherit}button{margin:10px 12px 0 0}p{margin:6px 0}
.team{margin-top:16px;border-top:1px solid var(--line);padding-top:8px}
.team label{display:flex;align-items:center;gap:8px;margin:10px 0;font-size:13px}
.team input{width:auto;margin:0;accent-color:var(--purple)}
.team code{display:block;padding:8px 12px;margin:6px 0;background:var(--soft);border-radius:8px;font-size:12px;user-select:text;overflow-wrap:anywhere}
</style>
