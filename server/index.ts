import { createServer } from 'node:http'
import { readFile, realpath } from 'node:fs/promises'
import { extname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { Service } from './service'

const dist = fileURLToPath(new URL('../dist/', import.meta.url))
const port = Number(process.env.PORT || 4173)
const host = '127.0.0.1:' + port
const cwd = await realpath(process.env.VIBE_PROJECT || '.')
const service = new Service(cwd)
const mime: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css',
  '.js': 'text/javascript',
  '.woff2': 'font/woff2',
}
const server = createServer(async (req, res) => {
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('X-Content-Type-Options', 'nosniff')
  res.setHeader(
    'Content-Security-Policy',
    "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; form-action 'none'",
  )
  const url = req.url || ''
  const fail = (code: number, error: string) => {
    res.writeHead(code, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({ error }))
  }
  if (
    req.headers.host !== host ||
    !['same-origin', 'none', undefined].includes(req.headers['sec-fetch-site'])
  )
    return fail(403, 'Origem inválida')
  if (url.startsWith('/api/')) {
    if (
      req.method !== 'POST' ||
      req.headers.origin !== 'http://' + host ||
      req.headers['content-type'] !== 'application/json' ||
      req.headers['x-vibe'] !== '1'
    )
      return fail(403, 'Origem inválida')
    try {
      let body = ''
      req.setEncoding('utf8')
      for await (const chunk of req) {
        body += chunk
        if (body.length > 64000) return fail(413, 'Mensagem muito longa.')
      }
      const data = await service.request(url.slice(5), JSON.parse(body))
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify(data))
    } catch (e) {
      fail(502, e instanceof Error ? e.message : 'Não foi possível consultar o Codex.')
    }
    return
  }
  if (req.method !== 'GET' || !(url === '/' || /^\/assets\/[\w.-]+\.(js|css|woff2)$/.test(url)))
    return fail(404, 'Não encontrado')
  const file = url === '/' ? 'index.html' : url
  try {
    const data = await readFile(join(dist, file))
    res.writeHead(200, { 'Content-Type': mime[extname(file)] })
    res.end(data)
  } catch {
    fail(404, 'Execute npm run build.')
  }
})
server.listen(port, '127.0.0.1', () => console.log('VibeGateway → http://' + host))
for (const signal of ['SIGTERM', 'SIGINT'])
  process.once(signal, async () => {
    server.close()
    await service.close()
    process.exit()
  })
