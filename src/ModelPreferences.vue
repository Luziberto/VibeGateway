<script setup lang="ts">
import AccountName from './AccountName.vue'
import VSelect from './VSelect.vue'
import {computed,ref,watch} from 'vue'
import {SlidersHorizontal,X} from '@lucide/vue'
import {t,translatedError} from './i18n'

const props=defineProps<{profile:string;name:string}>()
type Model={name:string;efforts:string[];tiers:Record<string,string>}
type Choices={model?:string;effort?:string;speed?:string}
const dialog=ref<HTMLDialogElement>()
const draft=ref<Choices>({})
const models=ref<Record<string,Model>>({})
const busy=ref(false), error=ref(''), loaded=ref(false)
const available=computed(()=>draft.value.model ? [models.value[draft.value.model]].filter(Boolean) : Object.values(models.value))
const efforts=computed(()=>[...new Set(available.value.flatMap(m=>m.efforts))])
const tiers=computed(()=>Object.fromEntries(available.value.filter(m=>!draft.value.effort||m.efforts.includes(draft.value.effort)).flatMap(m=>Object.entries(m.tiers))))
watch(efforts,list=>{if(draft.value.effort&&!list.includes(draft.value.effort)) delete draft.value.effort})
watch(tiers,list=>{if(draft.value.speed&&draft.value.speed!=='standard'&&!list[draft.value.speed]) delete draft.value.speed})

async function sync(save=false){
  busy.value=true
  error.value=''
  if(!save){
    loaded.value=false
    dialog.value?.showModal()
  }
  try{
    const data=await window.desktop!.invoke('modelPreferences',{id:props.profile,...(save?{values:{...draft.value}}:{})})
    models.value=data.models
    draft.value=data.values
    loaded.value=true
    if(save) dialog.value?.close()
  }catch(e){error.value=translatedError(e instanceof Error?e.message:String(e))}
  finally{busy.value=false}
}
</script>
<template>
  <button class="icon" :aria-label="t('Modelo e desempenho')" :title="t('Modelo e desempenho')" @click="sync()"><SlidersHorizontal :size="16"/></button>
  <dialog ref="dialog" class="card settings model-dialog" :aria-label="t('Modelo e desempenho')">
    <div class="between"><h2>{{ t('Modelo e desempenho') }}</h2><button class="icon" :aria-label="t('Fechar')" @click="dialog?.close()"><X/></button></div>
    <small><AccountName :id="profile" :name="name"/></small>
    <template v-if="loaded">
      <label>{{t('Modelo')}}<VSelect v-model="draft.model">
        <option :value="undefined">{{t('Herdar do cliente')}}</option>
        <option v-for="(m,id) in models" :key="id" :value="id">{{m.name}}</option>
      </VSelect></label>
      <label>{{t('Esforço')}}<VSelect v-model="draft.effort">
        <option :value="undefined">{{t('Herdar do cliente')}}</option>
        <option v-for="e in efforts" :key="e" :value="e">{{e}}</option>
      </VSelect></label>
      <label>{{t('Velocidade')}}<VSelect v-model="draft.speed">
        <option :value="undefined">{{t('Herdar do cliente')}}</option>
        <option value="standard">Standard</option>
        <option v-for="(name,id) in tiers" :key="id" :value="id">{{name}}</option>
      </VSelect></label>
      <p>{{Object.keys(models).length?t('Aplica-se aos próximos envios desta conta. Opções incompatíveis com o modelo do cliente serão ignoradas.'):t('Catálogo indisponível. Abra o perfil no Codex para atualizar os modelos.')}}</p>
      <div class="between"><button class="outline" :disabled="busy" @click="draft={}">{{t('Herdar tudo')}}</button>
        <button class="primary" :disabled="busy" @click="sync(true)">{{t('Salvar preferências')}}</button></div>
    </template>
    <p v-if="error" role="alert">{{error}}</p>
  </dialog>
</template>
<style scoped>
.model-dialog{width:min(470px,92vw);max-height:90vh;margin:auto;text-align:left;color:inherit;overflow:auto}
.model-dialog:not([open]){display:none}
.model-dialog::backdrop{background:#15142d70}
.model-dialog label{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.model-dialog .vg-field{width:min(215px,100%)}
.model-dialog small{overflow-wrap:anywhere}
.model-dialog p{font-size:13px;color:var(--muted)}

</style>
