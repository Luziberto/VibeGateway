<script setup lang="ts">
import AccountName from './AccountName.vue'
import VSelect from './VSelect.vue'
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { ArrowLeft, ChevronRight } from '@lucide/vue'

import { accountLabel, emptyCatalog, type Catalog } from './catalog'
type Chat = Catalog['chats'][number]
const library = shallowRef(emptyCatalog())
const category = ref('chats')
const account = ref('')
const project = ref(-1)
const query = ref('')
const count = ref(40)
const selected = ref<Chat>()
const loading = ref(true)
const error = ref('')
const messages = shallowRef<{role: string; text: string}[]>([])
const projects = computed(() => library.value.projects.filter(p => !account.value || p.accounts.includes(account.value))
  .sort((a,b) => a.name.localeCompare(b.name)))
const profiles = computed(() => new Map(library.value.accounts.map(a => [a.id, a.name])))
const list = computed(() => {
  const term = query.value.toLowerCase().trim()
  return library.value.chats.filter(c =>
    (category.value === 'all' || (category.value === 'agents' ? c.internal :
      category.value === 'archived' ? c.archived && !c.internal : !c.archived && !c.internal)) &&
    (!account.value || c.account === account.value) &&
    (project.value === -1 || (c.project ?? -2) === project.value) &&
    (!term || [c.title,c.id,c.cwd,profiles.value.get(c.account),
      ...(c.project == null ? [] : [library.value.projects[c.project].name, ...(library.value.projects[c.project].aliases || [])])].join(' ').toLowerCase().includes(term)))
})
watch(account, () => { project.value = -1 })
watch([account, query, project, category], () => { count.value = 40 })
async function open(chat: Chat) {
  selected.value = chat
  error.value = ''
  messages.value = []
  loading.value = true
  try {
    const data = await window.desktop!.invoke('libraryRead', { id: chat.id })
    if (selected.value?.id === chat.id) messages.value = data
  } catch (e) {
    if (selected.value?.id === chat.id) error.value = String(e)
  } finally {
    if (selected.value?.id === chat.id) loading.value = false
  }
}
onMounted(async () => {
  try {
    library.value = await window.desktop!.invoke('library')
  } catch (e) { error.value = String(e) }
  finally { loading.value = false }
})
</script>

<template>
  <section class="card settings library">
    <template v-if="!selected">
      <div class="filters">
        <VSelect v-model="account" aria-label="Perfil de origem">
          <option value="">Todos os perfis ({{ library.accounts.length }})</option>
          <option v-for="a in library.accounts" :title="a.name" :key="a.id" :value="a.id">{{accountLabel(a,library.accounts)}}</option>
        </VSelect><AccountName v-if="account" :id="account" :accounts="library.accounts" icon-only/>
        <VSelect v-model="project" aria-label="Projeto de origem">
          <option :value="-1">Todos os projetos ({{ projects.length }})</option>
          <option :value="-2">Sem vínculo de projeto</option>
          <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }} · {{ p.roots.join(', ') }}</option>
        </VSelect>
        <VSelect v-model="category" aria-label="Tipo de registro">
          <option value="chats">Conversas</option>
          <option value="archived">Arquivadas</option>
          <option value="agents">Agentes e revisões</option>
          <option value="all">Todos os registros</option>
        </VSelect>
        <input v-model="query" type="search" placeholder="Buscar título, caminho ou ID" aria-label="Buscar na biblioteca" />
      </div>
      <p>{{ list.length }} registros · Da atualização mais recente à mais antiga.</p>
      <p v-if="account">Perfil {{ account }}</p>
      <p v-if="project >= 0">{{ library.projects[project].roots.join(' · ') }}</p>
      <p v-if="!loading && !library.accounts.length">Em Uso e limites, clique em Sincronizar perfis.</p>
      <button class="entry" v-for="c in list.slice(0,count)" :key="c.id" @click="open(c)">
        <span><b>{{ c.title }}</b><small><AccountName :id="c.account" :accounts="library.accounts"/> · {{ c.project == null ? c.cwd : library.projects[c.project].name }} · {{ new Date(c.updated * 1000).toLocaleString('pt-BR') }}{{ c.internal ? ' · Interno' : '' }}{{ c.archived ? ' · Arquivada' : '' }}{{ c.backup ? ' · Backup' : '' }}</small></span>
        <ChevronRight />
      </button>
      <button class="link" v-if="list.length > count" @click="count += 40">Mostrar mais</button>
    </template>
    <template v-else>
      <button class="link" @click="selected = undefined; error = ''; loading = false"><ArrowLeft />Voltar à biblioteca</button>
      <h2>{{ selected.title }}</h2>
      <p><AccountName :id="selected.account" :accounts="library.accounts"/> · {{ selected.cwd }} · {{ selected.id }}</p>
      <p v-if="!loading && !error && !messages.length">Registro sem mensagens de texto.</p>
      <article v-for="(message, i) in messages" :key="i">
        <b>{{ message.role === 'user' ? 'Você' : 'Codex' }}</b>
        <div>{{ message.text }}</div>
      </article>
    </template>
    <p role="status" v-if="loading">Carregando…</p>
    <p role="alert" v-if="error">{{ error }}</p>
  </section>
</template>

<style scoped>
.library { overflow-wrap: anywhere }
.filters { display: grid; grid-template-columns: repeat(auto-fit,minmax(190px,1fr)); gap: 12px }
.filters select, .filters input { margin: 0; min-width: 0; width: 100%; padding: 10px; border: 1px solid var(--line); background: var(--soft); color: inherit; border-radius: 8px }
.entry { display: flex; width: 100%; align-items: center; text-align: left; justify-content: space-between; border-top: 1px solid var(--line); padding: 15px 8px; gap: 12px }
.entry:hover { background: var(--soft) }
.entry span { min-width: 0 }
.entry b, small { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis }
small { color: var(--muted); margin-top: 5px }
h2, .entry:first-of-type, article { margin-top: 18px }
article { padding: 16px; border-radius: 10px; background: var(--soft) }
article div { margin-top: 8px; white-space: pre-wrap; line-height: 1.6 }
</style>
