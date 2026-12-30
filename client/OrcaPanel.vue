<script setup lang="ts">
import {onMounted,onUnmounted,ref} from 'vue'
import {Workflow} from '@lucide/vue'
import {t} from './i18n'

const state=ref({installed:false,command:'',reserved:0})
const busy=ref(false),error=ref(''),done=ref(false)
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
onMounted(()=>{void update();timer=window.setInterval(()=>void update(),5000)})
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
    <p v-if="error" role="alert">{{error}}</p>
  </section>
</template>
<style scoped>
summary{cursor:pointer;color:var(--purple);font-size:13px;margin:8px 0}
input{box-sizing:border-box;width:100%;margin:8px 0;padding:9px 12px;background:transparent;border:1px solid var(--line);border-radius:8px;font:inherit;color:inherit}button{margin:10px 12px 0 0}p{margin:6px 0}
</style>
