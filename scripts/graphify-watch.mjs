import { spawn } from 'node:child_process'
import { lstatSync, readdirSync, readFileSync, watch } from 'node:fs'
import { join } from 'node:path'

// Watch each source directory separately so build trees never get inotify handles.
const watchers = new Map()
let timer
let running = false

function scan(dir = '.') {
  if (!watchers.has(dir)) {
    watchers.set(dir, watch(dir, (event, name) => {
      if (name && (ignored(name) || /(~|\.sw[px]|\.tmp|\.pyc)$/.test(name))) return
      if (event === 'rename') {
        const path = join(dir, name ?? '')
        if (!name || watchers.has(path) || lstatSync(path, { throwIfNoEntry: false })?.isDirectory()) refresh()
      }
      schedule()
    }))
  }
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory() && !ignored(entry.name)) scan(join(dir, entry.name))
  }
}

const excluded = new Set(['.git', 'graphify-out', '__pycache__', '.venv'])
for (const line of readFileSync('.graphifyignore', 'utf8').split('\n')) {
  if (line.endsWith('/')) excluded.add(line.split('/').at(-2))
}
function ignored(name) {
  return excluded.has(name) || name.startsWith('.env')
}

function refresh() {
  for (const watcher of watchers.values()) watcher.close()
  watchers.clear()
  scan()
}

function schedule(delay = 3000) {
  clearTimeout(timer)
  timer = setTimeout(update, delay)
}

async function update() {
  if (running) return schedule()
  running = true
  const child = spawn('graphify', ['update', '.', '--no-cluster'], { stdio: 'inherit' })
  const code = await new Promise(resolve => child.once('close', resolve))
  running = false
  if (code !== 0) {
    console.error('Graphify update failed, retrying in 30 seconds')
    schedule(30000)
  }
}

delete process.env.PYTHONHOME
delete process.env.PYTHONPATH
scan()
update()
