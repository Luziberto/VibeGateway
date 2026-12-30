<script setup lang="ts">
import {computed,inject,ref,nextTick,type Ref} from 'vue'
import {CircleHelp} from '@lucide/vue'
import {accountLabel,type Catalog,type Account} from './catalog'
const props=defineProps<{id?:string;name?:string|null;label?:string;accounts?:Account[];iconOnly?:boolean}>()
const library=inject<Ref<Catalog>|null>('accountCatalog',null)
const pool=computed(()=>props.accounts??library?.value.accounts??[])
const entry=computed(()=>pool.value.find(a=>a.id===props.id) ??
  (!props.id && pool.value.filter(a=>a.name===props.name).length===1?pool.value.find(a=>a.name===props.name):undefined))
const raw=computed(()=>props.name||entry.value?.name||'')
const email=computed(()=>raw.value.includes('@')?raw.value:'')
const text=computed(()=>accountLabel({id:props.id||entry.value?.id||'',name:raw.value,label:props.label||entry.value?.label},pool.value))
const tip=ref<HTMLElement>()
const shown=ref(false)
async function show(){
  shown.value=true
  const el=tip.value
  await nextTick()
  if(!shown.value||!el?.isConnected)return
  if(!el.matches(':popover-open'))el.showPopover?.()
  if(el){
    const rect=el.parentElement!.getBoundingClientRect()
    el.style.left=Math.max(8,Math.min(innerWidth-el.offsetWidth-8,rect.left+rect.width/2-el.offsetWidth/2))+'px'
    el.style.top=(rect.top>el.offsetHeight+10?rect.top-el.offsetHeight-6:rect.bottom+6)+'px'
  }
}
function hide(){shown.value=false;tip.value?.hidePopover?.()}
</script>
<template>
  <span class="account-name"><template v-if="!iconOnly">{{text}}</template>
    <span v-if="email" class="account-help" tabindex="0" role="img" :aria-label="email"
      @mouseenter="show" @mouseleave="hide" @focus="show" @blur="hide" @keydown.esc="hide" @click.stop.prevent="show">
      <CircleHelp :size="14"/><span ref="tip" popover="manual" role="tooltip">{{shown?email:''}}</span>
    </span>
  </span>
</template>
<style scoped>
.account-name{display:inline;overflow-wrap:anywhere}
.account-name .account-help{display:inline-flex;vertical-align:middle;color:var(--muted);cursor:help;margin-inline-start:5px;align-items:center}
.account-help:hover,.account-help:focus{color:var(--purple)}
.account-help [popover]{position:fixed;inset:auto;margin:0;max-width:min(360px,95vw);border:0;border-radius:7px;background:#232037;color:white;box-shadow:0 4px 16px #14112630;padding:7px 10px;white-space:normal;font:500 12px/1.4 system-ui;overflow-wrap:anywhere;pointer-events:none}
.account-help [popover]:not(:popover-open){display:none}
</style>
