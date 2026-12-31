<script setup lang="ts">
import AccountName from './AccountName.vue'
import VSelect from './VSelect.vue'
import { t } from './i18n'

import {computed} from 'vue'
import {ArrowUp,ArrowDown} from '@lucide/vue'
import {accountLabel,workspaceLabel,sharedWith,ordered,type Account} from './catalog'
const props=defineProps<{accounts:Account[]; modelValue:string[]}>()
const emit=defineEmits<{ 'update:modelValue':[ids:string[]] }>()
const rows=computed(()=>ordered(props.accounts,props.modelValue))
function move(i:number,to:number) {
  const ids=rows.value.map(a=>a.id)
  ids.splice(to,0,...ids.splice(i,1))
  emit('update:modelValue',ids.filter(id=>id===ids[to] || props.modelValue.includes(id)))
}
function toggle(id:string){
  emit('update:modelValue',props.modelValue.includes(id)?props.modelValue.filter(k=>k!==id):[...props.modelValue,id])
}
function balance(a:Account,mins:number) {
  const w=a.limits?.find(w=>w.windowDurationMins===mins)
  return w && (!w.resetsAt||w.resetsAt*1000>Date.now())?Math.max(0,100-w.usedPercent)+'%':'—'
}
</script>
<template>
  <div class="scroll-grid priority">
    <table>
      <thead><tr><th>{{ t('Ordem') }}</th><th>{{ t('Perfil') }}</th><th>5 h</th><th>{{ t('Semana') }}</th><th>{{ t('Mover') }}</th></tr></thead>
      <tbody><tr v-for="(a,i) in rows" :key="a.id">
        <td><VSelect compact :model-value="i+1" :aria-label="t('Posição de')+' '+accountLabel(a,accounts)" @change="move(i,Number(($event.target as HTMLSelectElement).value)-1)">
          <option v-for="n in rows.length" :key="n" :value="n">{{n}}</option>
        </VSelect></td>
        <td><AccountName :id="a.id" :name="a.name" :accounts="accounts"/><small>{{a.connected===false?t('Login indisponível'):workspaceLabel(a)}}</small>
          <small v-if="sharedWith(a,rows)">{{ t('Mesma cota de') }} {{sharedWith(a,rows)}}</small></td>
        <td>{{balance(a,300)}}</td><td>{{balance(a,10080)}}</td>
        <td><div class="moves">
          <button class="outline" :aria-pressed="modelValue.includes(a.id)" :aria-label="t('Preferida')+' '+accountLabel(a,accounts)" @click="toggle(a.id)">{{modelValue.includes(a.id)?t('Preferida'):t('Auto')}}</button>
          <button type="button" class="outline" :disabled="i===0" :aria-label="t('Subir')+' '+accountLabel(a,accounts)" @click="move(i,i-1)"><ArrowUp/></button>
          <button type="button" class="outline" :disabled="i===rows.length-1" :aria-label="t('Descer')+' '+accountLabel(a,accounts)" @click="move(i,i+1)"><ArrowDown/></button>
        </div></td>
      </tr></tbody>
    </table>
  </div>
</template>
<style scoped>
.priority{max-height:48vh;overflow:auto;margin:12px 0}.moves{display:flex;gap:5px}.moves button{padding:6px;margin:0}.moves svg{width:15px;height:15px}
.moves button[aria-pressed=true]{background:var(--purple);color:white}
.priority select{min-width:56px;padding:6px}.priority td,.priority th{padding:10px 12px}.priority th{position:sticky;top:0;background:var(--soft);z-index:1}
.priority td:nth-child(2){overflow-wrap:anywhere;white-space:normal;min-width:160px}.priority small{white-space:normal;overflow-wrap:anywhere}
</style>
