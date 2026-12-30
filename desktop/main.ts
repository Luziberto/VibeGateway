import messages from '../shared/messages.json'
import {
  app,
  BrowserWindow,
  Menu,
  Tray,
  Notification,
  dialog,
  ipcMain,
  nativeImage,
  session,
} from 'electron'
import { join, resolve, delimiter } from 'node:path'
import { pathToFileURL } from 'node:url'
import { execFileSync } from 'node:child_process'
import { readFileSync, existsSync, mkdirSync, writeFileSync, unlinkSync, statSync } from 'node:fs'
import { Service } from '../server/service'
import type { Snapshot } from '../shared/types'

app.setName('VibeGateway')
const linux = process.platform === 'linux',
  mac = process.platform === 'darwin'
const home = app.getPath('home')
const settingsFile = join(app.getPath('userData'), 'preferences.json')
const autoDir = join(process.env.XDG_CONFIG_HOME || join(home, '.config'), 'autostart')
const autoFile = join(autoDir, 'io.vibegateway.desktop.desktop')
const icon = join(app.getAppPath(), 'desktop', 'icon.png')
const index = join(app.getAppPath(), 'dist', 'index.html')
const url = pathToFileURL(index).href
if (
  process.platform !== 'win32' &&
  !process.env.PATH?.split(delimiter).includes(join(home, '.local', 'bin'))
)
  process.env.PATH = [
    process.env.PATH,
    join(home, '.local', 'bin'),
    '/opt/homebrew/bin',
    '/usr/local/bin',
  ].join(delimiter)

let keepWindow = true
let previousBounds: Electron.Rectangle | undefined
let win: BrowserWindow,
  tray: Tray | undefined,
  service: Service | undefined,
  quitting = false,
  closing = false
let usage = 'Desconectado',
  notified = false,
  checking = false
function translate(key:string) {
  if (prefs.language==='pt-BR' || !Object.hasOwn(messages,key)) return key
  return messages[key as keyof typeof messages][prefs.language==='es'?1:0]
}
function usageLabel(label:string) {
  return translate(label).replace('Semana ·',translate('Semana')+' ·')
}
let prefs = {
  language:'en',
  project: app.isPackaged ? '' : resolve('.'),
  background: true,
  alerts: false,
  threshold: 80,
}
try {
  Object.assign(prefs, JSON.parse(readFileSync(settingsFile, 'utf8')))
} catch {}
if (process.env.VIBE_PROJECT) prefs.project = resolve(process.env.VIBE_PROJECT)
function persist() {
  mkdirSync(app.getPath('userData'), { recursive: true })
  writeFileSync(settingsFile, JSON.stringify(prefs), { mode: 0o600 })
}
function autostart(on?: boolean) {
  if (!app.isPackaged) return false
  if (!linux) {
    if (on !== undefined) app.setLoginItemSettings({ openAtLogin: on })
    return app.getLoginItemSettings().openAtLogin
  }
  if (on === true) {
    const exe = process.env.APPIMAGE || process.execPath
    if (/[\r\n]/.test(exe)) throw Error('Caminho inválido.')
    const quoted = exe.replace(/%/g, '%%').replace(/["$`\\]/g, '\\$&')
    mkdirSync(autoDir, { recursive: true })
    writeFileSync(
      autoFile,
      '[Desktop Entry]\nType=Application\nName=VibeGateway\nExec="' + quoted + '"\n',
      { mode: 0o600 },
    )
  } else if (on === false && existsSync(autoFile)) unlinkSync(autoFile)
  return existsSync(autoFile)
}
function state() {
  return {
    ...prefs,
    auto: autostart(),
    packaged: app.isPackaged,
    tray: !!tray,
    notifications: Notification.isSupported(),
    connected: !!service?.connected,
    version: app.getVersion(),
  }
}
function show() {
  if (closing || quitting) return
  if (!win) return
  if (win.isDestroyed()) {
    void createWindow()
    return
  }
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
}
function updateTray(label: string) {
  if (!tray) return
  label=usageLabel(label)
  tray.setToolTip('VibeGateway · ' + label)
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: translate('Abrir VibeGateway'), click: show },
      { label, enabled: false },
      { type: 'separator' },
      { label: translate('Sair do VibeGateway'), click: () => app.quit() },
    ]),
  )
}
function track(data: Snapshot) {
  const next =
    data.limits
      .map(
        (l) =>
          (l.windowDurationMins === 10080 ? 'Semana' : l.windowDurationMins / 60 + 'h') +
          ' · ' +
          l.usedPercent +
          '%',
      )
      .join('   ') || 'Cotas indisponíveis'
  if (next !== usage) {
    usage = next
    updateTray(usage)
  }
  if (!data.limits.length) return
  const high = data.limits.some((l) => l.usedPercent >= prefs.threshold)
  if (high && !notified && prefs.alerts && Notification.isSupported()) {
    const alert = new Notification({ title: 'VibeGateway · '+translate('Alerta de uso'), body: usageLabel(usage), icon })
    alert.on('click', show)
    alert.show()
    notified = true
  }
  if (!high) notified = false
}
function hasTray() {
  if (!linux) return true
  try {
    return execFileSync(
      'gdbus',
      [
        'call',
        '--session',
        '--dest',
        'org.freedesktop.DBus',
        '--object-path',
        '/org/freedesktop/DBus',
        '--method',
        'org.freedesktop.DBus.NameHasOwner',
        'org.kde.StatusNotifierWatcher',
      ],
      { encoding: 'utf8', timeout: 1200 },
    ).includes('true')
  } catch {
    return false
  }
}
async function disconnect() {
  if (service?.busy)
    throw Error('Aguarde o término da execução ou interrompa o turno antes de desconectar.')
  const previous = service
  service = undefined
  notified = false
  usage = 'Desconectado'
  updateTray(usage)
  await previous?.close()
}
async function handle(action: string, data: Record<string, unknown>) {
  switch (action) {
    case 'retain':
      keepWindow = data.keep !== false
      return
    case 'state':
      return state()
    case 'minimize':
      win.minimize()
      return
    case 'maximize':
      if (win.isMaximized()) win.unmaximize()
      else win.maximize()
      return
    case 'close':
      win.close()
      return
    case 'choose': {
      const result = await dialog.showOpenDialog(win, {
        title: translate('Selecione o projeto do Codex'),
        properties: ['openDirectory'],
      })
      if (!result.canceled) {
        await disconnect()
        prefs.project = result.filePaths[0]
        persist()
      }
      return state()
    }
    case 'settings': {
      if (
        typeof data.alerts !== 'boolean' ||
        typeof data.background !== 'boolean' ||
        typeof data.auto !== 'boolean' ||
        ![70, 80, 90, 95].includes(Number(data.threshold))
      )
        throw Error('Preferências inválidas.')
      if (data.auto !== autostart()) autostart(data.auto)
      prefs = {
        ...prefs,
        alerts: data.alerts,
        background: data.background,
        language: ['en','es','pt-BR'].includes(String(data.language)) ? String(data.language) : prefs.language,
        threshold: Number(data.threshold),
      }
      persist()
      updateTray(usage)
      return state()
    }
    case 'disconnect':
      await disconnect()
      return state()
    case 'connect':
      if (!prefs.project || !existsSync(prefs.project) || !statSync(prefs.project).isDirectory())
        throw Error('Escolha uma pasta de projeto existente.')
      service ??= new Service(prefs.project)
  }
  if (!service) throw Error('Conecte o Codex local.')
  const current = service
  try {
    const result = await current.request(action, data)
    if (service !== current) throw Error('A conexão foi encerrada.')
    if (action === 'connect' || action === 'snapshot') track(result as Snapshot)
    return result
  } catch (e) {
    if (action === 'connect' && current === service && !current.busy) await disconnect()
    throw e
  }
}
async function createWindow() {
  keepWindow = true
  win = new BrowserWindow({
    width: 1360,
    height: 900,
    ...previousBounds,
    minWidth: 800,
    minHeight: 580,
    show: false,
    title: 'VibeGateway',
    icon,
    backgroundColor: '#f8f9fc',
    titleBarStyle: 'hidden',
    frame: mac,
    webPreferences: {
      preload: join(__dirname, 'preload.cjs'),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webviewTag: false,
    },
  })
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  win.webContents.on('will-navigate', (e) => e.preventDefault())
  win.on('close', (e) => {
    if (quitting) return
    e.preventDefault()
    if (prefs.background && tray && hasTray()) {
      if (keepWindow) win.hide()
      else {
        previousBounds = win.getNormalBounds()
        win.destroy()
      }
    } else app.quit()
  })
  win.once('ready-to-show', show)
  await win.loadFile(index)
}
async function start() {
  Menu.setApplicationMenu(
    mac
      ? Menu.buildFromTemplate([{ role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' }])
      : null,
  )
  session.defaultSession.setPermissionRequestHandler((_web, _permission, callback) => callback(false))
  session.defaultSession.setPermissionCheckHandler(() => false)
  ipcMain.handle('gateway', async (event, action, data) => {
    if (
      event.sender !== win.webContents ||
      event.senderFrame !== win.webContents.mainFrame ||
      event.senderFrame?.url !== url
    )
      throw Error('Origem inválida.')
    try {
      return { value: await handle(action, data) }
    } catch (e) {
      return { error: e instanceof Error ? e.message : 'Falha no aplicativo.' }
    }
  })
  if (hasTray()) {
    try {
      tray = new Tray(nativeImage.createFromPath(icon).resize({ width: mac ? 18 : 24 }))
      tray.on('click', show)
      updateTray(usage)
    } catch {
      tray = undefined
    }
  }
  await createWindow()
  setInterval(async () => {
    const target = service
    if (
      checking ||
      !target?.connected ||
      quitting ||
      (!win.isDestroyed() && win.isVisible()) ||
      (!prefs.alerts && !tray)
    )
      return
    checking = true
    try {
      const data = (await target.request('snapshot', {})) as Snapshot
      if (target === service) track(data)
    } catch {
      if (target === service) {
        usage = 'Conexão indisponível'
        updateTray(usage)
      }
    } finally {
      checking = false
    }
  }, 61000).unref()
}
if (!app.requestSingleInstanceLock()) app.quit()
else {
  app.on('window-all-closed', () => {
    if (!tray && !quitting) app.quit()
  })
  app.on('second-instance', show)
  app.on('activate', show)
  app.on('before-quit', (e) => {
    if (quitting) return
    e.preventDefault()
    if (closing) return
    if (
      service?.busy &&
      dialog.showMessageBoxSync({
        type: 'warning',
        buttons: [translate('Continuar trabalhando'), translate('Sair')],
        defaultId: 0,
        cancelId: 0,
        message: translate('Sair pode interromper a execução em andamento.'),
      }) !== 1
    )
      return
    closing = true
    void Promise.resolve(service?.close()).finally(() => {
      quitting = true
      tray?.destroy()
      app.quit()
    })
  })
  app
    .whenReady()
    .then(start)
    .catch((err) => {
      dialog.showErrorBox('VibeGateway', String(err))
      app.quit()
    })
}
