<script setup lang="ts">
import AccountName from './AccountName.vue'
import { t, locale } from './i18n'

import { computed } from 'vue'
import { Monitor, Server, Users, CircleAlert, BatteryCharging, ArrowRight } from '@lucide/vue'
import { clientStatus, profileName, type Account, type Catalog, type Routes } from './catalog'
const props = defineProps<{ catalog: Catalog; routes?: Routes; client: string; clientId?:string; ready: boolean; now: number; threshold: number }>()
defineEmits<{ navigate: [page: number]; accounts: [filter:string] }>()
const online = computed(() => props.routes?.servers?.map(id=>props.routes?.identities?.[id]||profileName(props.catalog,id)).join(', '))
const last = computed(() => Object.entries(props.routes?.projects ?? {}).sort((a,b) => b[1].at - a[1].at)[0])
const lastProject = computed(() => last.value?.[0].replace(/^project:/,'').replace(/^unassigned$/, t('Sem projeto')))
function remaining(a: Account, mins: number) {
  const w = a.limits?.find(l => l.windowDurationMins === mins)
  return !w || (w.resetsAt && w.resetsAt * 1000 <= props.now) ? null : Math.max(0, 100 - w.usedPercent)
}
const rows = computed(() => props.catalog.accounts.map(profile => {
  const live = props.routes?.usage?.[profile.id]
  const a = live && live.at > (profile.at ?? 0) ? { ...profile, ...live, connected: true, stale:false } : profile
  const windows = [remaining(a,300), remaining(a,10080)]
  const valid = windows.filter((n): n is number => n != null)
  const min = Math.min(...valid)
  const state: keyof typeof labels.value = a.stale || a.connected === false || !valid.length ? 'unknown' : min === 0 ? 'empty' :
    min <= 100 - props.threshold ? 'low' : 'ok'
  return {a, windows, state} as const
}).sort((a,b) => ['empty','low','ok','unknown'].indexOf(a.state) - ['empty','low','ok','unknown'].indexOf(b.state)))
const labels = computed(()=>({ok:t('Com saldo'), low:t('Saldo baixo'), empty:t('Esgotado'), unknown:t('Sem leitura')}))
const unique = computed(()=>{
  const seen=new Set<string>()
  return [...rows.value].sort((a,b)=>(b.a.at??0)-(a.a.at??0)).filter(({a})=>{
    if(!a.quotaId)return true
    if(seen.has(a.quotaId))return false
    seen.add(a.quotaId)
    return true
  })
})
const metrics = computed(() => [
  {label:t('Perfis vinculados'), value:rows.value.length, icon:Users, color:'#7354dc', key:'all'},
  {label:t('Com saldo'), value:unique.value.filter(r=>['ok','low'].includes(r.state)).length, icon:BatteryCharging, color:'#078368', key:'available'},
  {label:t('Saldo baixo'), value:unique.value.filter(r=>r.state==='low').length, icon:CircleAlert, color:'#be710c', key:'low'},
  {label:t('Esgotados'), value:unique.value.filter(r=>r.state==='empty').length, icon:CircleAlert, color:'#d0455c', key:'empty'},
])
const capacity = computed(()=>[300,10080].map((minutes,i)=>{
  const values=unique.value.flatMap(({a,windows})=>a.connected!==false && !a.stale && windows[i]!=null ? [windows[i]]:[])
  return {minutes, count:values.length, free:values.length ? Math.round(values.reduce((sum,x)=>sum+x,0)/values.length) : null}
}))
function date(at?: number) {
  return at ? new Date(at).toLocaleString(locale.value,{ day:'2-digit',month:'2-digit', hour:'2-digit', minute:'2-digit' }) : '—'
}
</script>

<template>
  <div class="pair">
    <button class="card identity" @click="$emit('navigate',3)">
      <Monitor/><span>{{ t('Cliente · Codex Desktop') }}<strong><AccountName :id="clientId" :name="client"/></strong><small>{{ ready ? clientStatus(routes) : t('Desktop fechado · perfil base') }}</small></span><ArrowRight/>
    </button>
    <button class="card identity" @click="$emit('navigate',2)">
      <Server/><span>{{ t('Servidor ·') }} {{online ? t('em uso') : t('último envio')}}<strong><template v-if="online"><template v-for="(id,i) in routes?.servers" :key="id">{{i?', ':''}}<AccountName :id="id" :name="routes?.identities?.[id]"/></template></template><AccountName v-else-if="last" :id="last[1].profile" :name="last[1].email"/><template v-else>{{t('Sem envio registrado')}}</template></strong>
      <small>{{ online ? t('Processando agora') : last ? lastProject + ' · ' + date(last[1].at) : t('Gerenciar contas e cotas') }}</small></span><ArrowRight/>
    </button>
  </div>
  <div class="metrics">
    <button v-for="m in metrics" :key="m.key" class="card summary" @click="$emit('accounts',m.key)" >
      <component :is="m.icon" :style="{color:m.color}"/>{{ m.label }}<strong>{{ m.value }}</strong>
    </button>
  </div>
  <section class="card capacity">
    <div class="between"><h2>{{t('Saldo médio disponível')}}</h2>
      <button class="link" @click="$emit('accounts','all')">{{t('Ver contas')}} <ArrowRight/></button>
    </div>
    <div v-for="item in capacity" :key="item.minutes" class="balance">
      <span>{{item.minutes===300?t('5 horas'):t('Semanal')}}</span>
      <div class="track"><i :style="{width:(item.free||0)+'%'}"/></div>
      <strong>{{item.free===null?'—':item.free+'%'}}</strong>
    </div>
    <p v-if="!rows.length">{{t('Sincronize os perfis do Codex.')}}</p>
    <p v-else>{{t('Cada cota com leitura válida tem o mesmo peso.')}}</p>
    <button v-if="unique.length<rows.length" class="link" @click="$emit('accounts','shared')">{{unique.length}} {{t('cotas distintas entre')}} {{rows.length}} {{t('perfis vinculados')}} <ArrowRight/></button>
    <button v-if="unique.some(r=>r.state==='unknown')" class="link" @click="$emit('accounts','unknown')">{{t('Sem leitura')}} · {{unique.filter(r=>r.state==='unknown').length}} <ArrowRight/></button>
  </section>
</template>
<style scoped>
.pair,.metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:16px}
.identity,.summary{padding:18px;text-align:left;justify-content:flex-start;gap:14px;font-size:12px;color:var(--muted)}
.identity span{min-width:0;flex:1}.identity strong,.identity small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.identity strong,.summary strong{color:var(--ink);margin:6px 0 3px;font-size:15px;letter-spacing:-.3px}
.identity small{font-size:12px}.identity>svg:first-child{background:#eee9ff;color:#6940df;width:40px;height:40px;padding:10px;border-radius:12px}
.identity:nth-child(2)>svg:first-child{background:#e1f6f1;color:#108368}
.metrics{grid-template-columns:repeat(4,minmax(0,1fr))}.summary{display:grid;grid-template-columns:20px 1fr;gap:6px 8px;padding:16px 18px}
.summary strong{grid-column:1/-1;font-size:27px;margin:0}.summary[aria-pressed=true],.identity:hover,.summary:hover{border-color:var(--purple)}
.capacity{padding:22px 24px;font-size:13px}.capacity .between{flex-wrap:wrap;gap:8px}
.balance{display:grid;align-items:center;grid-template-columns:80px 1fr 48px;gap:12px;margin:24px 0;font-variant-numeric:tabular-nums}
.balance strong{text-align:right}.track{height:10px;border-radius:9px;background:var(--soft);overflow:hidden}.track i{display:block;height:100%;background:var(--purple);border-radius:inherit}.balance+.balance i{background:#119982}
.capacity p{color:var(--muted);font-size:12px}.capacity>.link{margin:10px 18px 0 0}
@media(max-width:1000px){.metrics{grid-template-columns:repeat(2,1fr)}.pair{grid-template-columns:1fr}}
</style>
