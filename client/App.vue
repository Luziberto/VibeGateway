<script setup lang="ts">
import AccountName from './AccountName.vue'
import ProviderPanel from './ProviderPanel.vue'
import OrcaPanel from './OrcaPanel.vue'
import ActiveAgents from './ActiveAgents.vue'
import VSelect from './VSelect.vue'
import { t, locale, languages, isLanguage, saveLanguage, translatedError } from './i18n'

import { provide, computed, ref, watchEffect, onMounted, onUnmounted, nextTick, shallowRef } from 'vue'
import {
  LayoutDashboard,
  MessagesSquare,
  ChartNoAxesColumn,
  Settings2,
  Folder,
  Search,
  Plus,
  Menu,
  X,
  ArrowRight,
  ChevronRight,
  ChevronDown,
  RefreshCw,
  SquareTerminal,
  Clock3,
  Server,
  ArrowUp,
  Square,
  ArrowLeft,
  PlugZap,
  CircleAlert,
  Activity as Pulse,
  Check,
  MessageSquare,
  Info,
  PanelLeft,
  Minus,
  Moon,
  Sun,
  FolderOpen,
  MonitorUp,
} from '@lucide/vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import Activity from './Activity.vue'
import Dashboard from './Dashboard.vue'
import SshPanel from './SshPanel.vue'
import { accountLabel, profileName, type Routes } from './catalog'
import './panel.css'
import ProfileQuotas from './ProfileQuotas.vue'
import { emptyCatalog, overview } from './catalog'
import type { Session, Snapshot, History, Limit } from '../shared/types'
const desktop = window.desktop
const wry = desktop?.platform === 'wry'
const restored = ref(false)
const bridge = ref({ routes: undefined as Routes | undefined, codexPid: undefined as number | undefined, ready: false, started: 0, completed: 0, failed: 0 })
const opening = ref(false)
let launchingUntil = 0
let lastBridgeCheck = 0
async function checkBridge() {
  if (!wry) return
  try {
    lastBridgeCheck = Date.now()
    bridge.value = await desktop!.invoke('bridgeStatus')
    if (opening.value && bridge.value.ready) {
      opening.value = false
      notify(t('Codex Desktop conectado pelo Bridge'))
    } else if (opening.value && Date.now() > launchingUntil) {
      opening.value = false
      error.value = t('O Desktop não confirmou a conexão. Verifique a instalação e o login.')
    }
  } catch (e) {
    opening.value = false
    problem(e)
  }
}
async function launchDesktop() {
  opening.value = true
  launchingUntil = Date.now() + 30000
  error.value = ''
  try {
    await desktop!.invoke('openDesktop')
    await checkBridge()
  } catch (e) {
    opening.value = false
    problem(e)
  }
}
const system = window.matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(system.matches)
const followSystem = () => (systemDark.value = system.matches)
system.addEventListener('change', followSystem)
onUnmounted(() => system.removeEventListener('change', followSystem))
const theme = ref(localStorage.getItem('theme') || (desktop ? 'system' : 'light'))
const dark = computed(() => (theme.value === 'system' ? systemDark.value : theme.value === 'dark'))
watchEffect(() => {
  document.documentElement.classList.toggle('dark', dark.value)
  localStorage.setItem('theme', theme.value)
})
const native = ref({
  clientProfile: '',
  clientUnavailable: false,
  project: '',
  version: '',
  alerts: false,
  warmup: false,
  sleep: false,
  auto: false,
  notifications: false,
  background: false,
  tray: false,
  packaged: false,
})
async function choose() {
  try {
    native.value = await desktop!.invoke('choose')
    error.value = ''
  } catch (e) {
    problem(e)
  }
}
const pages = computed(() => [t('Visão geral'), t('Conversas'), wry ? t('Contas e cotas') : t('Uso e limites'), wry ? t('Integrações') : t('Conexão'), t('Preferências'), t('Conversa'), t('Servidores SSH')])
const icons = [LayoutDashboard, wry ? Folder : MessagesSquare, ChartNoAxesColumn, wry ? PlugZap : Server, Settings2, MessageSquare, SquareTerminal]
const colors = ['#7959eb', '#3693ec', '#ec9346', '#1fb39a', '#dd5480']
const catalog = shallowRef(emptyCatalog())
provide('accountCatalog',catalog)
const connected = ref(false)
const snapshot = shallowRef<Snapshot>(overview(catalog.value))
async function loadCatalog() {
  if (wry) {
    const data = await desktop!.invoke('library')
    if (Array.isArray(data?.projects)) catalog.value = { ...data, chats: [] }
  }
  if (!connected.value) snapshot.value = overview(catalog.value)
}
const sourceLabel = computed(() => connected.value ? t('Codex local') :
  catalog.value.accounts.length ? 'VibeGateway' : t('Desconectado'))
const page = ref(0),
  project = ref(''),
  filter = ref(''),
  count = ref(15),
  menu = ref(false)
const chosenClient = ref('')
const savingClient = ref(false)
const clientName = ref('')
const client = computed(() => {
  const routes = bridge.value.routes
  if (native.value.clientUnavailable) return t('Perfil indisponível')
  if (routes) return routes.identities?.[routes.client] || t('Identidade não confirmada')
  if (clientName.value) return clientName.value
  if (native.value.clientProfile) return profileName(catalog.value,native.value.clientProfile)
  return t('Perfil padrão do Codex')
})
const quotaPanel = ref<InstanceType<typeof ProfileQuotas>>()
async function changeClient() {
  savingClient.value = true
  try {
    native.value = await desktop!.invoke('selectClient',{profile:chosenClient.value})
    clientName.value = ''
    await checkBridge()
    await quotaPanel.value?.refreshClient()
    notify(t('Perfil salvo. Abra o Codex Desktop para usar a conta.'))
  } catch (e) { problem(e) }
  finally { savingClient.value = false }
}
const dialog = ref<HTMLDialogElement>(),
  partial = ref(''),
  query = ref(''),
  draft = ref(''),
  current = ref(''),
  feed = ref<HTMLElement>()
const history = ref<History>({ messages: [], active: false })
const loading = ref(false),
  sending = ref(false),
  error = ref(''),
  toast = ref(''),
  now = ref(Date.now())
const threshold = ref(Number(localStorage.getItem('threshold') || 80)),
  compact = ref(localStorage.getItem('compact') === 'true')

if (desktop)
  watchEffect(() => {
    const keep = !!draft.value || sending.value || loading.value
    if (wry && !restored.value) return
    const view = wry
      ? { page: page.value, project: project.value }
      : undefined
    void desktop.invoke('retain', { keep, view }).catch(() => {})
  })
const recent = computed(() => [...snapshot.value.sessions].sort((a, b) => b.updated - a.updated))
const projects = computed(() => wry ? catalog.value.projects.map(p => p.name).sort((a,b) => a.localeCompare(b)) : [
  ...new Set([...recent.value.map(s => s.project), ...(connected.value
    ? [snapshot.value.project] : catalog.value.projects.map(p => p.name))].filter(Boolean)),
])
const active = computed(() => recent.value.find((s) => s.id === current.value))
const list = computed(() =>
  recent.value.filter(
    (s) =>
      (!project.value || s.project === project.value) && (!filter.value || s.status === filter.value),
  ),
)
const results = computed(() =>
  recent.value
    .filter((s) => (s.title + ' ' + s.project).toLowerCase().includes(query.value.toLowerCase()))
    .slice(0, 15),
)
const warn = computed(() => snapshot.value.limits.some((l) => l.usedPercent >= threshold.value))
const statuses = computed(() => ({ active: t('Em execução'), idle: t('Concluída'), error: t('Interrompida') }))
const fmt = computed(() => new Intl.RelativeTimeFormat(locale.value, { numeric: 'auto', style: 'short' }))
function ago(timestamp: number) {
  const mins = Math.floor((now.value - timestamp) / 60000)
  return mins < 1
    ? t('agora')
    : mins < 60
      ? fmt.value.format(-mins, 'minute')
      : mins < 1440
        ? fmt.value.format(-Math.floor(mins / 60), 'hour')
        : fmt.value.format(-Math.floor(mins / 1440), 'day')
}
function reset(l: Limit) {
  if (!l.resetsAt) return t('Sem previsão')
  const m = Math.ceil((l.resetsAt * 1000 - now.value) / 60000)
  return m <= 0
    ? t('Atualizando')
    : m >= 1440
      ? Math.floor(m / 1440) + 'd ' + Math.floor((m % 1440) / 60) + 'h'
      : (m >= 60 ? Math.floor(m / 60) + 'h ' : '') + (m % 60) + 'min'
}
function markdown(text: string) {
  return DOMPurify.sanitize(marked.parse(text, { async: false }), {
    ALLOWED_TAGS: [
      'p',
      'strong',
      'em',
      'pre',
      'code',
      'li',
      'ol',
      'ul',
      'br',
      'h1',
      'h2',
      'h3',
      'blockquote',
      'table',
      'thead',
      'tbody',
      'tr',
      'th',
      'td',
      'del',
    ],
    ALLOWED_ATTR: [],
  })
}
async function api<T>(name: string, data: object = {}): Promise<T> {
  if (desktop) return desktop.invoke(name, data)
  const r = await fetch('/api/' + name, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Vibe': '1' },
    body: JSON.stringify(data),
  })
  const result = await r.json()
  if (!r.ok) throw new Error(result.error)
  return result
}
function problem(e: unknown) {
  error.value = e instanceof Error ? translatedError(e.message) : t('Falha de conexão.')
}
let toastTimer: number
function notify(msg: string) {
  toast.value = msg
  clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (toast.value = ''), 3000)
}
function go(n: number, p = '') {
  page.value = wry && n === 1 ? 2 : n
  menu.value = false
  project.value = p
  filter.value = ''
  count.value = 15
  current.value = ''
  partial.value = ''
  draft.value = ''
  error.value = ''
  dialog.value?.close()
  window.scrollTo(0, 0)
}
async function openModal() {
  menu.value = false
  query.value = ''
  error.value = ''
  await nextTick()
  dialog.value?.showModal()
  dialog.value?.querySelector('input')?.focus()
}
let epoch = 0
async function refresh(connect = false, quiet = false) {
  if (loading.value) return
  const start = epoch
  loading.value = true
  try {
    if (!connect && !connected.value) {
      await loadCatalog()
    } else {
      const data = await api<Snapshot>(connect ? 'connect' : 'snapshot')
      if (start !== epoch) return
      snapshot.value = data
      connected.value = true
    }
    now.value = Date.now()
    if (connect) {
      go(0)
      notify(t('Codex local conectado'))
    } else if (!quiet) notify(t('Dados atualizados'))
  } catch (e) {
    problem(e)
  } finally {
    loading.value = false
  }
}
async function disconnect() {
  try {
    const state = await api<typeof native.value>('disconnect')
    if (desktop) native.value = state
    epoch++
    connected.value = false
    snapshot.value = overview(catalog.value)
    go(0)
    await loadCatalog()
  } catch (e) { problem(e) }
}
async function read(older = false) {
  const id = current.value
  if (!id) return
  const atBottom =
    !feed.value || feed.value.scrollHeight - feed.value.scrollTop - feed.value.clientHeight < 90
  try {
    const data = await api<History>('history', { id, cursor: older ? history.value.cursor : undefined })
    if (id !== current.value) return
    if (!data.active) partial.value = ''
    if (older) {
      history.value = {
        ...data,
        active: history.value.active,
        messages: [...data.messages, ...history.value.messages],
      }
    } else history.value = data
    await nextTick()
    if (!older && atBottom && feed.value) feed.value.scrollTop = feed.value.scrollHeight
  } catch (e) {
    if (id === current.value) problem(e)
  }
}
function chat(id = '') {
  if (!id && !connected.value) return
  const previousProject = project.value
  go(5)
  project.value = previousProject
  current.value = id
  history.value = { active: false, messages: [] }
  if (id) void read()
  else void nextTick(() => document.querySelector('textarea')?.focus())
}
async function submit() {
  const text = draft.value.trim(),
    old = current.value
  if (!connected.value || !text || sending.value || history.value.active) return
  error.value = ''
  sending.value = true
  try {
    const id = (await api<{ id: string }>('send', { id: old, text })).id
    if (page.value === 5 && current.value === old) {
      current.value = id
      draft.value = ''
      history.value = {
        active: true,
        messages: [...history.value.messages, { role: 'user', text }],
      }
    }
    await refresh(false, true)

  } catch (e) {
    problem(e)
  } finally {
    sending.value = false
  }
}
async function stop() {
  try {
    if (!connected.value) return
    await api('stop', { id: current.value })
    await refresh(false, true)
    await read()
  } catch (e) {
    problem(e)
  }
}
function key(e: KeyboardEvent) {
  if (!wry && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    void openModal()
  }
  if (e.key === 'Escape') menu.value = false
}
let timer: number,
  last = 0,
  reading = false
onMounted(() => {
  if (desktop)
    desktop
      .invoke('state')
      .then(async (s) => {
        native.value = s
        if (isLanguage(s.language)) locale.value = s.language
        chosenClient.value = s.clientProfile ?? ''
        threshold.value = s.threshold
        if (wry || !s.connected) await loadCatalog()
        if (s.connected) await refresh(true)
        const view = s.view
        if (wry && view && [0, 1, 2, 3, 4, 6, 7].includes(view.page)) {
          go(view.page === 7 ? 3 : view.page)
        }
        restored.value = true
      })
      .catch(problem)
  void checkBridge()
  window.addEventListener('keydown', key)
  timer = window.setInterval(async () => {
    if (document.hidden || reading || sending.value) return
    now.value = Date.now()
    if (
      wry &&
      (opening.value || (page.value <= 3 && now.value - lastBridgeCheck > 1800))
    )
      void checkBridge()
    if (!connected.value) return
    reading = true
    try {
      if (now.value - last > 30000) {
        last = now.value
        await refresh(false, true)
      }
      if (page.value === 5 && current.value && history.value.active) {
        const id = current.value
        const state = await api<{ active: boolean; text: string }>('progress', { id })
        if (current.value !== id) return
        if (!state.active) {
          await read()
          if (!history.value.active) await refresh(false, true)
        } else if (state.text !== partial.value) {
          const bottom =
            feed.value && feed.value.scrollHeight - feed.value.clientHeight - feed.value.scrollTop < 100
          partial.value = state.text
          await nextTick()
          if (bottom && feed.value) feed.value.scrollTop = feed.value.scrollHeight
        }
      }
    } catch (e) {
      problem(e)
    } finally {
      reading = false
    }
  }, 1000)
})
onUnmounted(() => {
  window.removeEventListener('keydown', key)
  clearInterval(timer)
})
async function save() {
  if (desktop) {
    const { auto, background, alerts } = native.value
    try {
      native.value = await desktop.invoke('settings', {
        auto,
        background,
        alerts,
        sleep: !!native.value.sleep,
        warmup: !!native.value.warmup,
        threshold: threshold.value,
        language: locale.value,
      })
    } catch (e) {
      problem(e)
      return
    }
  }
  saveLanguage()
  localStorage.setItem('threshold', String(threshold.value))
  localStorage.setItem('compact', String(compact.value))
  notify(t('Preferências salvas'))
}
</script>
<template>
  <div class="shell" :class="{ compact, 'native-panel': wry, desktop: !!desktop, mac: desktop?.platform === 'darwin' }">
    <div v-if="menu" class="veil" @click="menu = false"></div>
    <aside :class="{ open: menu }">
      <button class="brand" @click="go(0)">
        <svg viewBox="0 0 36 36" width="35" height="35" fill="none">
          <path d="M3 8L14 29Q17 34 20 29L33 5H26L17 22L9.5 8Z" fill="#7149f5" />
          <path d="M11 5H18L21 11L17.5 17.5Z" fill="#ae92ff" /></svg
        >VibeGateway
      </button>
      <nav>
        <button
          v-for="i in (wry ? [0, 2, 3, 6] : [0, 1, 2, 3])" :key="i"
          :class="{ selected: page === i && !project }"
          @click="go(i)"
        >
          <component :is="icons[i]" />{{ pages[i]
          }}<span v-if="i === 1" class="counter">{{ wry ? catalog.projects.length : recent.length }}</span
          ><i v-if="i === 2 && warn" class="dot orange" />
        </button>
        <template v-if="!wry">
        <div class="navlabel">{{ t('Projetos') }}</div>
        <button v-for="(p, i) in projects" :class="{ selected: project === p }" @click="go(1, p)">
          <Folder :style="{ color: colors[i % 5], fill: colors[i % 5] + '17' }" /><span
            class="truncate"
            >{{ p }}</span
          >
        </button>
        </template>
      </nav>
      <div class="bottom">
        <button class="navitem" :class="{ selected: page === 4 }" @click="go(4)">
          <Settings2 />{{ t('Preferências') }}
        </button>
        <button v-if="!wry" class="profile" @click="go(3)">
          <span class="avatar"><SquareTerminal /></span
          ><span
            ><b>{{ sourceLabel }}</b
            ><small>{{ connected ? t('Plano')+' ' + snapshot.plan : catalog.accounts.length + ' '+t('perfis vinculados') }}</small></span
          ><ChevronRight />
        </button>
      </div>
    </aside>
    <div class="body">
      <header>
        <button class="mobile icon" :aria-label="t('Abrir menu')" @click="menu = true"><Menu /></button>
        <div class="crumb">
          <PanelLeft /><span>{{ t('Workspace') }}</span><ChevronRight /><b>{{
            page === 5 ? t('Conversas') : pages[page]
          }}</b>
        </div>
        <button v-if="!wry" :aria-label="t('Buscar conversas')" class="search" @click="openModal()">
          <Search /><span>{{ t('Buscar conversas') }}</span><kbd>Ctrl K</kbd>
        </button>
        <button class="connection" @click="go(3)">
          <i class="dot" :class="{ orange: !connected && (wry ? !bridge.ready : !catalog.accounts.length) }" />{{
            wry && !connected ? (bridge.ready ? t('Desktop conectado') : t('Desktop fechado')) : sourceLabel
          }}
        </button>
        <button
          class="theme-btn icon"
          :aria-label="dark ? t('Usar tema claro') : t('Usar tema escuro')"
          @click="theme = dark ? 'light' : 'dark'"
        >
          <Sun v-if="dark" /><Moon v-else />
        </button>
        <div class="controls" v-if="desktop && !wry && desktop.platform !== 'darwin'">
          <button :aria-label="t('Minimizar')" @click="desktop.invoke('minimize')"><Minus /></button>
          <button :aria-label="t('Maximizar ou restaurar')" @click="desktop.invoke('maximize')">
            <Square />
          </button>
          <button :aria-label="t('Fechar janela')" @click="desktop.invoke('close')"><X /></button>
        </div>
      </header>
      <main>
        <div v-if="page !== 5" class="heading between">
          <div>
            <h1>{{ project || pages[page] }}</h1>
            <p>
              {{
                [
                  wry ? t('Acompanhe a conexão e o saldo disponível.') : t('Acompanhe suas conversas e o uso do Codex.'),
                  wry ? t('Organize a ordem de uso das cotas de cada projeto.') : t('Conversas por data de atualização, da mais recente à mais antiga.'),
                  wry ? t('Consulte os saldos e defina a prioridade de uso.') : t('Consumo e renovação das janelas do Codex.'),
                  wry ? t('Conecte o Codex Desktop e o Orca e acompanhe os agentes em execução.') : t('Gerencie a origem dos dados e das conversas.'),
                  t('Escolha como o painel deve aparecer e avisar você.'),
                  '',
                  t('Organize os perfis por prioridade na conexão remota.'),
                ][page]
              }}
            </p>
          </div>
          <button v-if="wry && page === 0 && !catalog.accounts.length" class="primary" :disabled="!quotaPanel || quotaPanel.busy" @click="quotaPanel?.sync()">
            <RefreshCw :class="{ spin: quotaPanel?.syncing }"/>{{ quotaPanel?.syncing ? t('Sincronizando…') : t('Sincronizar perfis') }}
          </button>
          <div class="actions" v-if="!wry && page < 3">
            <button class="icon outline" :title="t('Atualizar')" :aria-label="t('Atualizar')" @click="refresh()">
              <RefreshCw :class="{ spin: loading }" /></button
            ><button v-if="page < 2 && connected" class="primary" @click="chat()"><Plus />{{ t('Nova conversa') }}</button>
          </div>
        </div>
        <div v-if="error && !dialog?.open" class="notice" role="alert">
          <CircleAlert />{{ error }}<button @click="error = ''"><X /></button>
        </div>
        <ActiveAgents v-if="wry && page === 3" />
        <SshPanel v-if="wry && page === 6" />
        <Dashboard v-if="wry && page === 0" :catalog="catalog" :routes="bridge.routes" :client="client" :client-id="bridge.routes?.client||native.clientProfile"
          :ready="bridge.ready" :now="now" :threshold="threshold" @navigate="go" @accounts="key=>{go(2);quotaPanel?.showFilter(key)}" />
        <section v-if="wry && page === 3" class="card bridge-panel">
          <span class="bridge-icon"><MonitorUp /></span>
          <div>
            <h2>
              Codex Desktop
              <span class="status" :class="{ active: bridge.ready }"
                ><i class="dot" />{{
                  bridge.ready ? t('Bridge conectado') : opening ? t('Conectando…') : t('Bridge inativo')
                }}</span
              >
            </h2>
            <p>
              {{
                bridge.ready
                  ? (bridge.codexPid ? `${t('Servidor independente')} · PID ${bridge.codexPid} · ` : '') + t('Turnos concluídos ·')+' ' +
                    bridge.completed +
                    ' '+t('/ Falhas ou interrupções ·')+' ' +
                    bridge.failed
                  : t('Abra o Codex Desktop para trabalhar com os perfis configurados.')
              }}
            </p>
          </div>
          <button class="primary" @click="launchDesktop" :disabled="opening || savingClient || native.clientUnavailable || quotaPanel?.busy">
            <MonitorUp />{{
              opening ? t('Abrindo…') : bridge.ready ? t('Mostrar Desktop') : t('Abrir Codex Desktop')
            }}
          </button>
        </section>
        <OrcaPanel v-if="wry && page === 3"/>
        <ProviderPanel v-if="wry && page === 3"/>
        <section v-if="wry && page === 3" class="card settings client-settings">
          <h2><MonitorUp/>{{ t('Conta do cliente') }}</h2>
          <p>{{ bridge.ready ? t('Em uso') : t('Perfil selecionado') }} · <b><AccountName :id="bridge.routes?.client||native.clientProfile" :name="client"/></b></p>
          <p>{{ t('O cliente começa pelo último perfil com saldo na ordem padrão e só muda quando a cota acaba. Se todos esgotarem, a busca continua com a janela aberta. Cada projeto mantém sua própria ordem de consumo.') }}</p>
          <label>{{ t('Perfil para abrir o Desktop (base)') }}
            <VSelect v-model="chosenClient" :disabled="savingClient">
              <option value="">{{ t('Padrão do Codex') }}</option>
              <option v-for="a in catalog.accounts" :title="a.name" :key="a.id" :value="a.id" :disabled="!a.connected">{{accountLabel(a,catalog.accounts)}}</option>
            </VSelect><AccountName v-if="chosenClient" :id="chosenClient" icon-only/>
          </label>
          <button class="primary" :disabled="savingClient || opening || bridge.ready || connected || quotaPanel?.busy || (!native.clientUnavailable && chosenClient === (native.clientProfile || ''))" @click="changeClient">{{ t('Trocar cliente') }}</button>
          <p v-if="connected || bridge.ready">{{ t('Para mudar o perfil base,') }} {{ connected ? t('desconecte o monitor local') : '' }}{{ connected && bridge.ready ? ' '+t('e')+' ' : '' }}{{ bridge.ready ? t('feche o Codex Desktop') : '' }}{{ t('. Depois, abra o Desktop pelo painel.') }}</p>
          <p v-else>{{ t('O perfil base define as configurações de abertura. As regras dos projetos permanecem iguais.') }}</p>
          <button class="link" @click="go(2)">{{ t('Gerenciar contas e prioridades') }} <ArrowRight/></button>
        </section>

        <div v-if="!wry && warn && page === 0" class="notice">
          <CircleAlert />{{ t('Uso acima do alerta de') }} {{ threshold }}%.<button @click="go(2)">
            {{ t('Ver limites') }}
          </button>
        </div>
        <ProfileQuotas ref="quotaPanel" v-if="wry && restored" v-show="page === 2" :visible-page="page === 2" :threshold="threshold" :base-profile="native.clientProfile" :dashboard="page === 0" :catalog="catalog" :routes="bridge.routes" :ready="bridge.ready" :client="client" :now="now"
          @synced="loadCatalog().catch(problem)" @identity="clientName = $event" @failure="problem" :reset="reset" />
        <div v-if="!wry && (page === 0 || page === 2)" class="overview">
          <Activity :sessions="snapshot.sessions" />
          <section v-if="!connected" class="card limits">
            <h2><FolderOpen />{{ t('Codex local') }}</h2>
            <p>{{ t('Conecte o Codex local para iniciar uma conversa.') }}</p>
            <button class="link" @click="go(3)">{{ t('Configurar conexão') }}<ArrowRight /></button>
          </section>
          <section v-else class="card limits">
            <div class="between">
              <h2><ChartNoAxesColumn />{{ t('Uso do Codex') }}</h2>
              <span class="plan">{{ snapshot.plan }}</span>
            </div>
            <div class="window" v-for="(l, i) in snapshot.limits">
              <div class="between">
                <b>{{
                  l.windowDurationMins === 10080
                    ? t('Limite semanal')
                    : l.windowDurationMins
                      ? t('Janela de')+' ' + l.windowDurationMins / 60 + 'h'
                      : t('Limite de uso')
                }}</b><strong>{{ l.usedPercent }}%</strong>
              </div>
              <div
                class="bar"
                :class="{ second: i, high: l.usedPercent >= threshold }"
                role="meter"
                :aria-label="t('Uso')"
                :aria-valuenow="l.usedPercent"
                aria-valuemin="0"
                aria-valuemax="100"
              >
                <span :style="{ width: l.usedPercent + '%' }"></span>
              </div>
              <small><Clock3 />{{ t('Renova em') }} {{ reset(l) }}</small>
            </div>
            <p v-if="!snapshot.limits.length">{{ t('Limites indisponíveis para esta conta.') }}</p>
            <button class="link" @click="go(page === 2 ? 4 : 2)">
              {{ page === 2 ? t('Configurar alerta') : t('Ver detalhes de uso') }}<ArrowRight />
            </button>
          </section>
        </div>
        <section class="card table" v-if="!wry && page < 2">
          <div class="between tablehead">
            <h2>
              {{ page === 0 ? t('Conversas recentes') : t('Todas as conversas')
              }}<span class="counter" v-if="page">{{ list.length }}</span>
            </h2>
            <button v-if="!page" class="link" @click="go(1)">{{ t('Ver todas') }}<ArrowRight /></button>
            <label v-else-if="connected" class="status-filter"
              ><VSelect v-model="filter" :aria-label="t('Filtrar por status')">
                <option value="">{{ t('Todos os status') }}</option>
                <option v-for="(name, key) in statuses" :value="key">
                  {{ key === 'idle' ? t('Em repouso') : name }}
                </option></VSelect
              ></label>
          </div>
          <div class="row labels">
            <span>{{ t('Conversa') }}</span><span>{{ t('Projeto') }}</span><span>{{ t('Status') }}</span><span>{{ t('Atualização') }}</span><span />
          </div>
          <button
            class="row session"
            v-for="s in list.slice(0, page ? count : 6)"
            :key="s.id"
            @click="chat(s.id)"
          >
            <span class="title"
              ><span class="bubble" :class="s.status"
                ><component
                  :is="
                    s.status === 'active' ? Pulse : s.status === 'error' ? CircleAlert : MessageSquare
                  " /></span
              ><span class="truncate">{{ s.title }}</span></span
            >
            <span class="project"
              ><Folder :style="{ color: colors[projects.indexOf(s.project) % 5] }" />{{
                s.project
              }}</span
            >
            <span class="status" :class="s.status"
              ><i class="dot" />{{
                connected ? (s.status === 'idle' ? t('Em repouso') : statuses[s.status]) : t('Histórico')
              }}</span
            >
            <span class="time" :title="new Date(s.updated).toLocaleString(locale)">{{ ago(s.updated) }}</span><ChevronRight />
          </button>
          <div v-if="!list.length" class="empty">
            <MessagesSquare />{{ t('Nenhuma conversa encontrada.') }}<button
              class="link"
              @click="filter ? (filter = '') : connected ? chat() : go(3)"
            >
              {{ filter ? t('Limpar filtro') : connected ? t('Nova conversa') : t('Configurar conexão') }}
            </button>
          </div>
          <button class="more link" v-if="page && list.length > count" @click="count += 15">
            {{ t('Mostrar mais') }}<ChevronDown />
          </button>
        </section>
        <small class="foot" v-if="page < 3 && snapshot.more"
          >{{ t('Atividade e busca consideram as 100 conversas mais recentes deste projeto.') }}</small
        >
        <section class="card settings" v-if="!wry && page === 2">
          <h2><Info />{{ t('Sobre os dados') }}</h2>
          <p>
            {{ t('O gráfico conta conversas criadas por dia. As barras mostram a porcentagem já usada em cada janela. Os alertas aparecem no painel a partir de') }} {{ threshold }}%.
          </p>
          <p>
            {{
              !connected
                ? t('A visão geral exclui conversas arquivadas e registros internos de agentes.')
                : t('O gateway consulta os limites do Codex a cada minuto enquanto o painel está aberto.')
            }}
          </p>
        </section>
        <section class="card settings local-monitor" v-if="page === 3">
          <h2><Server />{{ wry ? t('Monitor de consumo') : 'Codex App Server' }}</h2>
          <p v-if="wry">
            {{ t('Acompanhe o consumo da conta local para receber alertas. A pasta do monitor não altera as regras dos projetos.') }}
          </p>
          <p v-if="!wry">
            {{ t('Use o login do Codex CLI neste computador. O gateway inicia um processo local via stdio, sem SSH. Somente conversas da conta atual no projeto configurado são listadas.') }}
          </p>
          <div class="detail"><span>{{ t('Origem') }}</span>{{ snapshot.version }}</div>
          <div class="detail" v-if="desktop">
            <span>{{ t('Projeto') }}</span
            ><code class="folderpath">{{ native.project || t('Nenhuma pasta selecionada') }}</code
            ><button v-if="!connected" class="link" :disabled="loading" @click="choose">
              <FolderOpen />{{ t('Escolher pasta') }}
            </button>
          </div>
          <div v-else class="detail"><span>{{ t('Projeto') }}</span>{{ snapshot.project }}</div>
          <div class="detail">
            <span>{{ t('Execução') }}</span>{{ connected ? t('Somente leitura') : t('Desconectado') }}
          </div>
          <p v-if="!wry">
            {{ t('Mensagens reais consomem a cota da sua conta. Para trocar de conta, encerre o gateway e configure a CLI antes de reiniciar.') }}
          </p>
          <button
            v-if="!connected"
            class="primary"
            :disabled="loading || (!!desktop && !native.project)"
            @click="refresh(true)"
          >
            <PlugZap />{{ loading ? t('Conectando…') : t('Conectar Codex local') }}</button
          ><button v-else class="outline" @click="disconnect">
            {{ t('Desconectar Codex local') }}
          </button>
        </section>
        <section v-if="page === 4" class="card settings">
          <h2><Settings2 />{{ t('Preferências do painel') }}</h2>
          <label class="detail">{{ t('Idioma') }}
            <VSelect id="language" v-model="locale">
              <option v-for="(name, code) in languages" :key="code" :value="code" :lang="code">{{ name }}</option>
            </VSelect>
          </label>
          <label class="detail"
            >{{ t('Aparência') }}<VSelect v-model="theme">
              <option value="system">{{ t('Seguir o sistema') }}</option>
              <option value="light">{{ t('Claro') }}</option>
              <option value="dark">{{ t('Escuro') }}</option>
            </VSelect></label
          >
          <label class="detail"
            >{{ t('Alerta de consumo') }}<VSelect v-model="threshold">
              <option v-for="n in [70, 80, 90, 95]" :value="n">{{ n }}%</option>
            </VSelect></label
          >
          <label v-if="!wry" class="detail">{{ t('Lista compacta') }}<input type="checkbox" v-model="compact" /></label>
          <template v-if="desktop">
            <h2 class="desktop-heading">
              <SquareTerminal />VibeGateway {{ wry ? 'Native' : 'Desktop' }}
              <small>v{{ native.version }}</small>
            </h2>
            <label class="detail"
              ><div>
                {{ t('Notificações de consumo') }}<small>{{
                  native.notifications
                    ? t('Um aviso quando o uso real atingir o limite de alerta.')
                    : t('Notificações indisponíveis neste sistema.')
                }}</small>
              </div>
              <input type="checkbox" v-model="native.alerts" :disabled="!native.notifications"
            /></label>
            <label v-if="wry" class="detail">
              <div>{{ t('Aquecimento semanal automático') }}
                <small>{{ t('Verifica todas as contas importadas a cada hora e envia um ping temporário por cota semanal inativa. Consome cota e pode iniciar a janela de 5 horas.') }}</small>
              </div>
              <input type="checkbox" v-model="native.warmup" />
            </label>
            <label v-if="wry" class="detail"
              ><div>
                {{ t('Economizar memória na bandeja') }}<small>{{
                  native.alerts
                    ? t('Desative as notificações de consumo para permitir a suspensão.')
                    : t('Quando não houver tarefas, encerra o Codex e pausa as consultas de uso até você reabrir o painel.')
                }}</small>
              </div>
              <input
                type="checkbox"
                v-model="native.sleep"
                :disabled="native.alerts || !native.background || !native.tray"
              />
            </label>
            <label class="detail"
              ><div>
                {{ t('Continuar em segundo plano') }}<small>{{
                  native.tray
                    ? t('Fechar a janela mantém o serviço na bandeja.')
                    : t('Sem bandeja compatível. Fechar a janela encerra o aplicativo.')
                }}</small>
              </div>
              <input
                type="checkbox"
                :checked="native.background && native.tray"
                :disabled="!native.tray"
                @change="native.background = !native.background"
            /></label>
            <label class="detail"
              ><div>
                {{ t('Iniciar com o sistema') }}<small v-if="!native.packaged"
                  >{{ t('Disponível na versão empacotada.') }}</small
                >
              </div>
              <input type="checkbox" v-model="native.auto" :disabled="!native.packaged"
            /></label>
          </template>
          <button class="primary" @click="save"><Check />{{ t('Salvar preferências') }}</button>
        </section>
        <section v-if="!wry && page === 5" class="card chat">
          <div class="chathead">
            <button class="icon" :aria-label="t('Voltar')" @click="go(1, project)"><ArrowLeft /></button>
            <h2 class="truncate">{{ active?.title || t('Nova conversa') }}</h2>
            <small>{{ active?.project || snapshot.project }}</small>
          </div>
          <div class="feed" ref="feed">
            <button v-if="history.cursor" class="more link" @click="read(true)">
              {{ t('Carregar anteriores') }}
            </button>
            <div class="empty" v-if="!current">
              <SquareTerminal />
              <h2>{{ t('Como posso ajudar?') }}</h2>
              {{ t('Codex local · somente leitura') }}
            </div>
            <article v-for="m in history.messages" :class="m.role">
              <b>{{ m.role === 'user' ? t('Você') : m.role === 'agent' ? 'Codex' : t('Aviso') }}</b>
              <div v-if="m.role === 'agent'" v-html="markdown(m.text)" />
              <p v-else>{{ m.text }}</p>
            </article>
            <article v-if="partial" class="agent">
              <b>Codex</b>
              <div v-html="markdown(partial)" />
            </article>
            <p v-if="history.active" class="working">
              <Pulse />{{ t('Codex em execução…') }}
            </p>
          </div>
          <form v-if="connected" @submit.prevent="submit">
            <textarea
              v-model="draft"
              :aria-label="t('Mensagem')"
              maxlength="16000"
              :placeholder="t('Envie uma mensagem…')"
              :disabled="sending"
              @keydown.enter.exact.prevent="submit"
            ></textarea>
            <button
              type="button"
              v-if="history.active"
              class="primary"
              :aria-label="t('Interromper')"
              @click="stop"
            >
              <Square /></button
            ><button v-else class="primary" :aria-label="t('Enviar')" :disabled="!draft.trim() || sending">
              <ArrowUp />
            </button>
          </form>
          <small v-if="connected">{{ t('Somente leitura · As mensagens usam sua cota · Shift + Enter para nova linha') }}</small>
          <small v-else>{{ t('Histórico importado · Somente leitura') }}</small>
        </section>
      </main>
    </div>
    <dialog v-if="!wry" ref="dialog" :aria-label="t('Buscar conversas')" @click.self="dialog?.close()">
      <div class="find">
        <Search /><input
          :aria-label="t('Buscar por conversa ou projeto')"
          v-model="query"
          :placeholder="t('Buscar por conversa ou projeto…')"
          @keydown.enter="results[0] && chat(results[0].id)"
        /><button :aria-label="t('Fechar')" @click="dialog?.close()"><X /></button>
      </div>
      <div class="results">
        <button v-for="s in results" @click="chat(s.id)">
          <MessageSquare /><span class="truncate">{{ s.title }}</span
          ><small>{{ s.project }}</small>
        </button>
        <p v-if="!results.length">{{ t('Nenhuma conversa encontrada.') }}</p>
      </div>
    </dialog>
    <div class="toast" role="status" v-if="toast"><Check />{{ toast }}</div>
  </div>
</template>
