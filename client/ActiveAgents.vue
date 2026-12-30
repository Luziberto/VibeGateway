<script setup lang="ts">
import {ref,onMounted,onUnmounted} from 'vue'
import {Activity} from '@lucide/vue'
import AccountName from './AccountName.vue'
import {t} from './i18n'

type Agent={teamRole?:number,providerLabel?:string,client:string,account:string,model?:string,session:string,started:number,retryAt?:number,offline?:boolean}
const now=ref(Date.now())
const agents=ref<Agent[]>([])
const unavailable=ref(false)
let timer:number,reading=false
async function refresh(){
  if(document.hidden||reading)return
  now.value=Date.now()
  reading=true
  try{
    const rows=await window.desktop!.invoke('activeAgents')
    agents.value=Array.isArray(rows)?rows:[]
    unavailable.value=false
  }catch{unavailable.value=true;agents.value=[]}
  finally{reading=false}
}
onMounted(()=>{void refresh();timer=window.setInterval(refresh,1000)})
onUnmounted(()=>clearInterval(timer))
</script>
<template>
  <section class="card live">
    <h2><Activity :size="18"/>{{t('Agentes ativos')}} <span>{{agents.length}}</span></h2>
    <p v-if="unavailable" role="alert">{{t('Não foi possível consultar os agentes.')}}</p>
    <p v-else-if="!agents.length">{{t('Nenhum agente em execução.')}}</p>
    <div v-else class="scroll">
      <table>
        <thead><tr><th>{{t('Cliente')}}</th><th>{{t('Conta')}}</th><th>{{t('Modelo')}}</th><th>{{t('Sessão')}}</th></tr></thead>
        <tbody><tr v-for="a in agents" :key="a.client+a.session+a.started">
          <td><i :class="{paused:a.retryAt}"/>{{a.client}}
            <small v-if="a.teamRole!==undefined">{{a.teamRole===0?t('Coordenador'):t('Agente')+' '+a.teamRole}}</small>
            <small v-if="a.offline">{{t('Aguardando reabertura do Orca')}}</small>
            <small v-else-if="a.retryAt" role="status">{{t('Aguardando cota')}} · {{a.retryAt>now ? t('Nova verificação em')+' '+Math.ceil((a.retryAt-now)/1000)+'s' : t('Verificando saldo')}}</small>
          </td>
          <td><span v-if="a.retryAt">—</span><template v-else-if="a.providerLabel">{{a.providerLabel}}</template><AccountName v-else :id="a.account"/></td>
          <td>{{a.model||'—'}}</td>
          <td><code :title="a.session">{{a.session.slice(0,8)}}…{{a.session.slice(-6)}}</code></td>
        </tr></tbody>
      </table>
    </div>
  </section>
</template>
<style scoped>
.live{margin-bottom:18px;padding:18px 22px;min-width:0}
h2{display:flex;align-items:center;gap:9px;font-size:16px;margin:0}
svg{color:var(--purple)}span{border-radius:6px;background:var(--soft);padding:3px 7px;font-size:12px}
p,th{color:var(--muted);font-weight:500;font-size:12px}p{margin:9px 0 0}
.scroll{overflow:auto;margin-top:10px}
table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}
td,th{padding:9px 16px 9px 0;white-space:nowrap}
td{border-top:1px solid var(--line)}i{display:inline-block;width:7px;height:7px;border-radius:50%;background:#15b585;margin-right:7px}
i.paused{background:#dea447}small{display:block;margin-top:4px;color:var(--muted)}
code{font-size:12px;user-select:text}
</style>
