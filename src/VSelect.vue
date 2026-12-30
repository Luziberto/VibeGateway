<script setup lang="ts" generic="T">
import { ChevronDown } from '@lucide/vue'
defineOptions({inheritAttrs:false})
const value = defineModel<T>()
defineProps<{compact?:boolean}>()
</script>
<template>
  <span class="vg-field" :class="{compact}">
    <select v-bind="$attrs" v-model="value" class="vg-select"><slot/></select>
    <ChevronDown aria-hidden="true"/>
  </span>
</template>
<style scoped>
.vg-field{position:relative;display:inline-flex;align-items:center;min-width:0;max-width:100%;vertical-align:middle}
.vg-field>svg{position:absolute;right:11px;pointer-events:none;width:15px;height:15px;color:var(--purple);transition:transform .15s}
.vg-field select.vg-select{appearance:none;display:block;cursor:pointer;width:100%;min-width:0;max-width:100%;height:38px;margin:0;padding:0 34px 0 12px;border-radius:10px;border:1px solid var(--line);background:var(--soft);color:var(--ink,inherit);font:inherit;font-size:13px;font-weight:500;text-overflow:ellipsis;transition:border-color .15s,box-shadow .15s}
.vg-field.compact select.vg-select{height:32px;padding-left:9px;padding-right:28px;min-width:62px}
.vg-field select:not(:disabled):hover{border-color:var(--purple)}
.vg-field select:focus-visible,.vg-field select:open{outline:0;border-color:var(--purple);box-shadow:0 0 0 3px color-mix(in srgb,var(--purple) 14%,transparent)}
select:open+svg{transform:rotate(180deg)}
.vg-field select:disabled{opacity:.55;cursor:not-allowed}
:global(.dark) .vg-select{color-scheme:dark}
@supports (appearance:base-select){
  .vg-field select.vg-select,.vg-select::picker(select){appearance:base-select}
  .vg-field select.vg-select{display:flex;align-items:center;overflow:hidden}
  .vg-select::picker-icon{display:none}
  .vg-select::picker(select){background:white;color:var(--ink,#202330);border:1px solid var(--line);border-radius:12px;box-shadow:0 10px 36px #13113624;padding:5px;margin-block:5px;max-height:min(340px,55vh);max-width:92vw;min-width:anchor-size(width)}
  :global(.dark .vg-select::picker(select)){background:#1b1f2b;color:#eef0f8}
  .vg-select :deep(option){font-size:13px;padding:9px 12px;border-radius:7px;cursor:pointer;overflow-wrap:anywhere}
  .vg-select :deep(option:checked){color:var(--purple);background:color-mix(in srgb,var(--purple) 11%,transparent);font-weight:600}
  .vg-select :deep(option:not(:disabled):hover){background:color-mix(in srgb,var(--purple) 16%,transparent)}
}
</style>
