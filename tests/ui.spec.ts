import { test, expect } from '@playwright/test'
import { demo, historyFor, simulate } from './demo'
test.use({ launchOptions: { executablePath: process.env.CHROMIUM } })
test.beforeEach(async ({page}) => {
  await page.addInitScript(()=>localStorage.setItem('vibegateway.language','pt-BR'))
})
for (const width of [1440, 390]) {
  test('painel e conversas ' + width, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    await page.setViewportSize({ width, height: width > 500 ? 960 : 844 })
    await page.route('**/api/**', route => {
      const method = route.request().url().split('/').pop()
      const { id, text } = route.request().postDataJSON()
      if (method === 'send') return route.fulfill({json:{id:simulate(undefined,text)}})
      if (method === 'progress') return route.fulfill({json:{active:false}})
      if (method === 'history') return route.fulfill({json:historyFor(demo.sessions.find(s=>s.id===id)!)})
      return route.fulfill({json:{...demo, demo:false}})
    })
    await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
    await expect(page.locator('.session')).toHaveCount(0)
    await expect(page.getByText('Nova conversa')).toHaveCount(0)
    await page.locator('.connection').click()
    await page.getByText('Conectar Codex local').click()
    await expect(page.locator('.session')).toHaveCount(6)
    await page.evaluate(() => document.fonts.ready)
    await page.screenshot({ path: '/tmp/vibe-' + width + '.png' })
    expect(await page.evaluate(() => document.body.scrollWidth)).toBe(width)
    await page.getByLabel('Período').selectOption({ label: 'Últimos 7 dias' })
    await page.getByText('Nova conversa').click()
    await page.locator('textarea').fill('Teste de integração')
    await page.getByLabel('Enviar').click()
    await expect(page.locator('article.agent')).toContainText('Mensagem registrada')
    await page.keyboard.press('Control+k')
    await page.locator('dialog input').fill('Teste de integração')
    await page.keyboard.press('Enter')
    await expect(page.locator('article.user')).toContainText('Teste de integração')
    await page.getByLabel('Voltar').click()
    await page.getByLabel('Filtrar por status').selectOption('error')
    await expect(page.locator('.session').first()).toContainText('Interrompida')
    await page.locator('.connection').click()
    await expect(page.getByText('Desconectar Codex local')).toBeVisible()
    expect(errors).toEqual([])
  })
}
test('mantém rascunho quando o envio falha', async ({ page }) => {
  await page.route('**/api/connect', (r) =>
    r.fulfill({
      json: { sessions: [], limits: [], plan: 'Pro', demo: false, project: 'teste', version: 'teste' },
    }),
  )
  await page.route('**/api/send', (r) => r.fulfill({ status: 502, json: { error: 'Falha simulada' } }))
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await page.locator('.connection').click()
  await page.getByText('Conectar Codex local').click()
  await page.locator('.actions .primary').click()
  await page.locator('textarea').fill('Não perder esta mensagem')
  await page.getByLabel('Enviar').click()
  await expect(page.getByRole('alert')).toContainText('Falha simulada')
  await expect(page.locator('textarea')).toHaveValue('Não perder esta mensagem')
})

test('contas em um único servidor local', async ({ page }) => {
  await page.addInitScript(() => {
    let active = 'A'
    window.desktop = {
      platform: 'wry',
      async invoke(action, data: { op?: string; sessionId?: string } = {}) {
        if (action === 'state') return { threshold: 80, connected: false }
        if (action === 'profileQuotas') {
          if (data.op === 'switch') active = data.sessionId!
          return { busy: false, rows: ['A', 'B'].map(id => ({
            id, name: id, active: id === active, plan: 'plus',
            limits: id === active ? [{ usedPercent: id === 'A' ? 25 : 50, windowDurationMins: 300 }] : undefined,
          })) }
        }
        return {}
      },
    }
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await page.locator('nav').getByText('Contas e cotas').click()
  const panel = page.locator('.quotas')
  await expect(panel).toContainText('75% livre')
  await panel.getByText('Ativar', { exact: true }).click()
  await expect(panel).toContainText('plus · 5 h · 1,25')
  await panel.getByRole('button', { name: 'Ocultar sessão local' }).click()
  await expect(panel.locator('.quota-row')).toHaveCount(1)
  await panel.getByText('Mostrar sessões ocultas').click()
  await expect(panel.locator('.quota-row')).toHaveCount(2)
})

test('cotas importadas e projetos sem histórico', async ({ page }) => {
  await page.addInitScript(() => {
    const accounts = [{ id: 'a', name: 'Ana', plan: 'plus', limits: [{ usedPercent: 12, windowDurationMins: 300 }] }]
    window.desktop = {
      platform: 'wry',
      async invoke(action) {
        if (action === 'state') return { threshold: 80, connected: false }
        if (action === 'libraryAccounts') return accounts
        if (action === 'library') return { accounts, projects: [{ id: 0, roots: ['/a'], name: 'Projeto', accounts: ['a'] }],
          chats: [{ account: 'a', id: 't', title: 'Histórico original', project: 0, updated: 1234 }] }
        if (action === 'libraryRead') return [{ role: 'user', text: 'Mensagem original' }]
        return {}
      },
    }
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await page.locator('nav').getByText('Contas e cotas').click()
  await expect(page.locator('.quotas')).toContainText('88% livre')
  await expect(page.locator('nav').getByText('Projeto', { exact:true })).toHaveCount(0)
  await page.locator('nav').getByText('Contas e cotas').click()
  await expect(page.locator('nav').getByText('Projetos')).toHaveCount(0)
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await page.getByLabel('Aplicar ordem a').selectOption('project:Projeto')
  await expect(page.locator('.quota-transfer')).toContainText('/a')
  await page.keyboard.press('Escape')
  await page.keyboard.press('Control+k')
  await expect(page.locator('dialog[open], textarea, .session, .chat, .library, .alternate')).toHaveCount(0)
  await expect(page.locator('body')).not.toContainText('Histórico original')
  await page.locator('.connection').click()
  await expect(page.getByLabel('ID do chat')).toHaveCount(0)
})

test('ordem por projeto inclui todos os perfis', async ({ page }) => {
  await page.addInitScript(() => {
    let rules = {}
    window.desktop = {
      platform: 'wry',
      async invoke(action, data: { rules?: Record<string,string[]> } = {}) {
        if (action === 'state') return { threshold: 80, connected: false }
        if (action === 'library') return {
          accounts: [{id: 'a', name: 'Ana'}, {id:'b', name:'Bia'}],
          projects: [{id:0, name:'Loja', roots:['/loja'], accounts:['a']}], chats:[]
        }
        if (action === 'failover') {
          if (data.rules) rules = data.rules
          return rules
        }
        return {}
      }
    }
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await page.locator('nav').getByText('Contas e cotas').click()
  const form = page.locator('.quota-transfer')
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await page.getByLabel('Aplicar ordem a').selectOption('project:Loja')
  await expect(form.locator('tbody tr')).toHaveCount(2)
  await expect(form.locator('input[type=checkbox]')).toHaveCount(0)
  await form.getByLabel('Subir Bia',{exact:true}).click()
  await form.getByText('Salvar ordem').click()
  await expect(form).not.toBeVisible()
  await expect(page.locator('tbody').first()).toContainText('Bia')
  await page.locator('nav').getByText('Integrações').click()
  await page.locator('nav').getByText('Contas e cotas').click()
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await page.getByLabel('Aplicar ordem a').selectOption('project:Loja')
  await expect(form.getByLabel('Posição de Bia')).toHaveValue('1')
  await expect(form.getByLabel('Posição de Ana')).toHaveValue('2')
  await form.getByText('Usar ordem padrão').click()
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await page.getByLabel('Aplicar ordem a').selectOption('project:Loja')
  await expect(form.getByLabel('Posição de Ana')).toHaveValue('1')
})

test('dashboard separa cliente e último servidor, filtros e troca de perfil', async ({page}) => {
  await page.addInitScript(() => {
    let selected = ''
    const accounts = ['Ana','Bia','Caio','Davi'].map((name,i)=>({
      name,id:name.toLowerCase(),connected:true,plan:'plus',at:Date.now(),
      limits:[{windowDurationMins:300,usedPercent:[25,95,100,10][i],resetsAt:Date.now()/1000+(i===3?-20:3600)}],
    }))
    window.desktop={platform:'wry', async invoke(action,data:{profile?:string}={}) {
      if(action==='selectClient') selected=data.profile!
      if(action==='state'||action==='selectClient')return {threshold:80,connected:false,clientProfile:selected}
      if(action==='library')return {accounts,projects:[{name:'Loja',id:1,roots:['/loja'],accounts:['ana']}]}
      if(action==='bridgeStatus')return {ready:false}
      if(action==='profileQuotas')return {rows:[{active:true,name:selected==='bia'?'Bia':'Ana',id:'1'}]}
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await expect(page.locator('.identity').first()).toContainText('Ana')
  await expect(page.locator('.summary strong')).toHaveText(['4','2','1','1'])
  await page.getByRole('button',{name:/Esgotados/}).click()
  await expect(page.locator('.quota-row')).toHaveCount(1)
  await expect(page.locator('.quota-row')).toContainText('Caio')
  await page.locator('nav').getByText('Visão geral').click()
  await page.locator('.identity').first().click()
  await page.getByLabel('Perfil para abrir').selectOption('bia')
  await page.getByRole('button',{name:'Trocar cliente'}).click()
  await expect(page.locator('.client-settings b')).toHaveText('Bia')
})

test('projeto distingue preferência e envio confirmado', async ({page})=>{
  await page.addInitScript(()=>{
    window.desktop={platform:'wry',async invoke(action) {
      if(action==='state')return {threshold:80,connected:false}
      if(action==='library')return {accounts:[{id:'a',name:'Ana'},{id:'b',name:'Bia',connected:true}],projects:[{name:'Loja',id:0,roots:['/loja']}]}
      if(action==='bridgeStatus')return {ready:true,routes:{client:'a',clientState:'waiting',identities:{a:'Ana'},projects:{'project:Loja':{profile:'b',email:'Bia',at:Date.now()}}}}
      if(action==='failover')return {'prefer:project:Loja':['a']}
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await expect(page.locator('.identity strong')).toHaveText(['Ana','Bia'])
  await expect(page.locator('.identity').first()).toContainText('aguardando renovação automática')
  await page.locator('.identity').last().click()
  await expect(page.locator('.quota-row').filter({hasText:'Ana'})).toContainText('Cliente')
  await expect(page.locator('.quota-row').filter({hasText:'Bia'})).toContainText('Último envio')
  await page.locator('.connection').click()
  await page.getByLabel('Perfil para abrir').selectOption('b',{force:true})
  await expect(page.getByRole('button',{name:'Trocar cliente'})).toBeDisabled()
})

test('ordena todos os perfis do debian-local', async ({page})=>{
  await page.addInitScript(()=>{
    let rules={'*':['.codex']}
    let scanned=false
    const accounts=['.codex','.codex-alt','.codex-pdf211'].map(id=>({id,name:id,connected:true,limits:[]}))
    window.desktop={platform:'wry', async invoke(action,data:any={}) {
      if(action==='state')return {threshold:80,connected:false}
      if(action==='library')return {accounts:[],projects:[]}
      if(action==='profileQuotas')return {rows:[]}
      if(action!=='ssh')return {}
      if(data.op==='scan')scanned=true
      if(data.op==='save')rules={'*':data.order}
      if(data.op==='check')return {busy:true}
      if(data.op==='poll')return {source:rules['*'][0],destination:rules['*'][1]}
      return {accounts:scanned?accounts:[],connected:false,rules}
    }}
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await page.getByText('Servidores SSH',{exact:true}).first().click()
  await page.getByRole('button',{name:'Atualizar cotas'}).click()
  await page.getByLabel('Posição de Conta 2').selectOption('1')
  await page.getByLabel('Posição de Conta 3').selectOption('2')
  await expect(page.getByText('Testar ordem')).toBeDisabled()
  await page.getByText('Salvar ordem').click()
  await page.getByText('Testar ordem').click()
  await expect(page.getByText(/Troca automática confirmada/)).toContainText('Conta 2 → Conta 3')
})

test('separa as contas centrais dos perfis do Debian',async({page})=>{
  await page.addInitScript(()=>{
    let saved=false
    window.desktop={platform:'wry',async invoke(action,data:any={}){
      if(action==='state')return {threshold:80,connected:false}
      if(action==='library')return {accounts:[],projects:[]}
      if(action==='profileQuotas')return {rows:[]}
      if(action==='sshDesktop' && data.central && saved) (window as any).centralOpened=true
      if(action!=='ssh')return {}
      if(data.op==='save' && data.central && data.order.join(',')==='central1')saved=true
      const id=data.central?'central1':'.codex'
      return {accounts:[{id,name:id,connected:true,limits:[]}],connected:false,rules:{'*':data.central&&!saved?[]:[id]}}
    }}
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await page.getByText('Servidores SSH',{exact:true}).first().click()
  await expect(page.getByLabel('Posição de Conta')).toHaveValue('1')
  await page.getByRole('button',{name:'Contas do VibeGateway'}).click()
  await expect(page.getByLabel('Posição de Conta')).toHaveCount(0)
  await expect(page.getByLabel('Posição de central1')).toHaveValue('1')
  await page.getByLabel('Pasta do projeto no Debian').fill('/srv/loja')
  await page.getByText('Salvar ordem').click()
  await page.getByText('Abrir Desktop via SSH').click()
  await expect.poll(()=>page.evaluate(()=>(window as any).centralOpened)).toBe(true)
})

test('mantém a indicação de duplicados na lista ordenada',async({page})=>{
  await page.addInitScript(()=>{
    let rules={}
    const accounts=['pessoal','empresa','copia'].map((id,i)=>({id,name:'ana@example.test',connected:true,plan:i?'team':'plus',
      workspaceId:i?'work':'home',workspaceName:i?'Loja':'Pessoal',quotaId:i?'business-seat':'private',
      limits:[{usedPercent:10,windowDurationMins:300}]}))
    window.desktop={platform:'wry',async invoke(action,data:any={}){
      if(action==='state')return {threshold:80,connected:false}
      if(action==='library')return {accounts,projects:[{id:0,name:'Loja',roots:['/loja'],accounts:['empresa']}]}
      if(action==='profileQuotas')return {rows:[]}
      if(action==='failover'){if(data.rules)rules=data.rules;return rules}
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  await expect(page.locator('.summary strong')).toHaveText(['3','2','0','0'])
  await page.getByRole('button',{name:/cotas distintas/}).click()
  await expect(page.getByLabel('Filtrar saldo')).toHaveValue('shared')
  await expect(page.locator('.quota-row')).toHaveCount(2)
  await page.locator('nav').getByText('Contas e cotas').click()
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await page.getByLabel('Aplicar ordem a').selectOption('project:Loja')
  await expect(page.getByLabel('Workspace do projeto')).toHaveCount(0)
  await expect(page.getByLabel('Conta preferida')).toHaveCount(0)
  await expect(page.locator('dialog tbody tr')).toHaveCount(3)
  await page.getByLabel('Posição de ana 1').selectOption('1')
  await page.getByText('Salvar ordem').click()
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await page.getByLabel('Aplicar ordem a').selectOption('project:Loja')
  await expect(page.getByLabel('Posição de ana 1')).toHaveValue('1')
})

test('contas separa uso ao vivo, ordenação visual e prioridade persistida',async({page})=>{
  await page.addInitScript(()=>{
    let rules:Record<string,string[]>={'*':['c','a','b']}
    let refreshes=0
    const accounts=['ana@example.test','bia@example.test','caio@example.test'].map((name,i)=>({
      id:'abc'[i],name,connected:true,plan:i?'plus':'team',at:Date.now(),
      limits:[{windowDurationMins:300,usedPercent:[42,89,33][i],resetsAt:Date.now()/1000+4000},{windowDurationMins:10080,usedPercent:25,resetsAt:Date.now()/1000+88888}]
    }))
    window.desktop={platform:'wry',async invoke(action,data:any={}) {
      if(action==='state')return {threshold:80,connected:false}
      if(action==='library')return {accounts,projects:[]}
      if(action==='bridgeStatus')return {ready:true,routes:{client:'b',clientState:'ready',servers:['c'],identities:{b:accounts[1].name},projects:{unassigned:{profile:'a',at:Date.now()}}}}
      if(action==='profileQuotas'){
        if(data.op==='refresh'){refreshes++;accounts[0].limits[0].usedPercent=42+refreshes}
        return {rows:[]}
      }
      if(action==='failover'){if(data.rules)rules=data.rules;return rules}
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  await page.locator('nav').getByText('Contas e cotas').click()
  await expect(page.locator('.quota-row').filter({hasText:'bia'})).toContainText('Cliente')
  await expect(page.locator('.quota-row').filter({hasText:'caio'})).toContainText('Servidor')
  await expect(page.locator('.quota-row b').first()).toHaveText('caio')
  await page.getByLabel('Ordenar visualização').selectOption('name')
  await expect(page.locator('.quota-row b').first()).toHaveText('ana')
  await page.getByRole('button',{name:'Ordenar perfis'}).click()
  await expect(page.getByLabel('Posição de caio')).toHaveValue('1')
  await page.getByLabel('Posição de bia').selectOption('1')
  await page.getByText('Salvar ordem').click()
  await page.getByLabel('Ordenar visualização').selectOption('priority')
  await expect(page.locator('.quota-row b').first()).toHaveText('bia')
  const meter=page.locator('.quota-row').filter({has:page.locator('.person b').getByText('ana',{exact:true})}).locator('.meter b').first()
  const previous=await meter.innerText()
  await page.getByRole('button',{name:'Atualizar',exact:true}).click()
  await expect(meter).not.toHaveText(previous)
  const row=page.locator('.quota-row').first()
  expect(await row.evaluate(el=>el.getBoundingClientRect().height)).toBeLessThan(80)
  await page.screenshot({path:'test-results/contas.png'})
  await page.locator('.theme-btn').click()
  await page.getByLabel('Filtrar saldo').focus()
  await page.keyboard.press('Space')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Filtrar saldo')).toHaveValue('available')
  await page.screenshot({path:'test-results/contas-dark.png'})
  await page.setViewportSize({width:390,height:844})
  await page.screenshot({path:'test-results/contas-mobile.png',fullPage:true})
  expect(await row.locator(".row-end > button.icon").evaluateAll(buttons=>new Set(buttons.map(el=>el.getBoundingClientRect().top)).size)).toBe(1)
  expect(await row.locator('.meter').evaluateAll(ms=>ms[0].getBoundingClientRect().top===ms[1].getBoundingClientRect().top)).toBe(true)
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('remoção exige confirmação e não duplica a lista na visão geral',async({page})=>{
  await page.addInitScript(()=>{
    let accounts=['Ana','Bia'].map(name=>({id:name,name,connected:true,limits:[{windowDurationMins:300,usedPercent:25}]}))
    window.desktop={platform:'wry',async invoke(action,data:any={}){
      if(action==='state')return {threshold:80,connected:false,clientProfile:'Ana'}
      if(action==='library')return {accounts,projects:[]}
      if(action==='libraryAccounts')return accounts
      if(action==='removeProfile'){accounts=accounts.filter(a=>a.id!==data.id);return true}
      if(action==='profileQuotas')return {rows:[]}
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  await expect(page.locator('.capacity')).toContainText('75%')
  await expect(page.locator('.quota-row:visible')).toHaveCount(0)
  await page.screenshot({path:'test-results/resumo.png'})
  await page.getByRole('button',{name:'Ver contas',exact:true}).click()
  const remove=page.getByRole('button',{name:'Remover do Gateway'})
  await page.getByLabel('Remover conta · Ana').click()
  await expect(remove).toBeDisabled()
  await page.keyboard.press('Escape')
  await page.getByLabel('Remover conta · Bia').click()
  await page.getByRole('button',{name:'Cancelar'}).click()
  await expect(page.locator('.quota-row')).toHaveCount(2)
  await page.getByLabel('Remover conta · Bia').click()
  await remove.click()
  await expect(page.locator('.quota-row')).toHaveCount(1)
  await expect(page.locator('.quota-row')).toContainText('Ana')
})

test('login isolado, cancelamento e código com Desktop aberto',async({page})=>{
  await page.addInitScript(()=>{
    const accounts=[{id:'a',name:'Ana',connected:true}]
    let waiting=false, cancelled=false, opened=false, device=false
    window.desktop={platform:'wry',async invoke(action,data:any={}){
      if(action==='state')return {threshold:80,connected:false,clientProfile:'a'}
      if(action==='bridgeStatus')return {ready:true,routes:{client:'a',servers:[]}}
      if(action==='library')return {accounts:[...accounts],projects:[]}
      if(action==='libraryAccounts')return accounts
      if(action==='profileQuotas'){
        if(data.op==='cancelLogin'){cancelled=true;return {}}
        if(data.op==='login'){
          if(data.label!=='Trabalho')throw new Error('missing label')
          opened=false
          device=data.device
          waiting=true
          return {busy:true,login:true,device,code:device?'ABCD-1234':''}
        }
        if(waiting && cancelled){
          waiting=cancelled=false
          throw new Error('Login cancelado.')
        }
        if(data.op==='openDevice'){opened=true;return {}}
        if(waiting && opened){
          waiting=false
          accounts.push({id:'b',name:'Bia',connected:true})
          return {added:true,rows:[]}
        }
        return {busy:waiting,device,rows:[],code:waiting && device?'ABCD-1234':''}
      }
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  await page.locator('nav').getByText('Contas e cotas').click()
  await expect(page.locator('.connection')).toContainText('Desktop conectado')
  const method=page.getByLabel('Método de login')
  await expect(method).toHaveValue('desktop')
  await page.getByRole('button',{name:'Adicionar conta'}).click()
  await page.getByLabel('Nome da conta').fill('Trabalho')
  await page.locator('dialog[open]').getByRole('button',{name:'Adicionar conta'}).click()
  await expect(page.getByText('Entre na nova janela do ChatGPT.')).toBeVisible()
  await expect(method).toBeDisabled()
  await expect(page.locator('.sign-in code')).toHaveCount(0)
  await page.getByRole('button',{name:'Cancelar'}).click()
  await expect(page.getByText('Login cancelado.')).toBeVisible()
  await method.selectOption('device')
  await page.getByRole('button',{name:'Adicionar conta'}).click()
  await page.getByLabel('Nome da conta').fill('Trabalho')
  await page.locator('dialog[open]').getByRole('button',{name:'Adicionar conta'}).click()
  await expect(page.locator('.sign-in code')).toHaveText('ABCD-1234')
  await page.getByRole('button',{name:'Abrir navegador'}).click()
  await expect(page.locator('.quota-row')).toHaveCount(2)
  await expect(method).toHaveValue('desktop')
  await expect(page.locator('.quota-row').filter({hasText:'Ana'})).toContainText('Cliente')
  await expect(page.locator('.sign-in code')).toHaveCount(0)
})

test('nome da conta e tooltip sem expor o ID',async({page})=>{
  await page.addInitScript(()=>{
    let account={id:'ana-example-test',name:'ana@example.test',label:'Estúdio',connected:true}
    window.desktop={platform:'wry',async invoke(action,data:any={}){
      if(action==='state')return {threshold:80,connected:false,clientProfile:account.id}
      if(action==='library')return {accounts:[account],projects:[]}
      if(action==='libraryAccounts')return [account]
      if(action==='activeAgents')return [{client:'Orca',account:account.id,session:'teste-1234567890',model:'modelo'}]
      if(action==='profileQuotas')return {rows:[]}
      if(action==='renameProfile' && data.id===account.id){account={...account,label:data.label};return true}
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  await expect(page.locator('.identity strong').first()).toHaveText('Estúdio')
  await page.locator('nav').getByText('Contas e cotas').click()
  await page.getByRole('button',{name:'Renomear conta · Estúdio'}).click()
  await page.getByLabel('Nome da conta').fill('Loja')
  await page.locator('dialog[open]').getByText('Salvar').click()
  await expect(page.locator('.person b')).toHaveText('Loja')
  await page.locator('nav').getByText('Integrações').click()
  const checks=page.locator('.live tbody tr td:nth-child(2)')
  await expect(checks).toHaveText('Loja')
  await checks.locator('.account-help').hover()
  await expect(checks.getByRole('tooltip')).toBeVisible()
  await expect(checks.getByRole('tooltip')).toHaveText('ana@example.test')
  await page.screenshot({path:'test-results/label.png'})
  await page.mouse.move(1,1)
  await expect(checks.getByRole('tooltip')).toBeHidden()
})

test('arraste salva a prioridade, preserva filtros e respeita exceções',async ({page})=>{
  await page.addInitScript(()=>{
    let rules:Record<string,string[]>={'*':['a','b','c'],'project:Loja':['c','b','a']}
    const accounts=['Ana','Bia','Caio'].map((name,i)=>({id:'abc'[i],name,connected:true,limits:[{windowDurationMins:300,usedPercent:i===1?100:10}]}))
    window.desktop={platform:'wry',async invoke(action,data:any={}){
      if(action==='state')return {threshold:80,connected:false}
      if(action==='library')return {accounts,projects:[{id:0,name:'Loja',roots:['/loja'],accounts:['a']}]}
      if(action==='profileQuotas')return {rows:[]}
      if(action==='failover'){
        if(data.rules){
          if((window as any).failSave)throw new Error('Falha ao salvar')
          rules=data.rules
          ;(window as any).savedOrder=rules
        }
        return rules
      }
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  const tab=page.locator('nav').getByText('Contas e cotas')
  await tab.click()
  const list=page.locator('.quota-row .person b')
  const grip=(name:string)=>page.getByRole('button',{name:'Mover '+name,exact:true})
  await expect(list).toHaveText(['Ana','Bia','Caio'])
  await grip('Caio').hover()
  await page.mouse.down()
  await grip('Ana').hover()
  await expect(page.locator('.quota-row.before')).toHaveCount(1)
  await page.screenshot({path:'test-results/arraste.png'})
  await page.keyboard.press('Escape')
  await page.mouse.up()
  expect(await page.evaluate(()=>(window as any).savedOrder)).toBeUndefined()
  await list.last().dragTo(list.first())
  await expect(list).toHaveText(['Caio','Ana','Bia'])
  await expect(page.locator('dialog[open]')).toHaveCount(0)
  expect(await page.evaluate(()=>(window as any).savedOrder)).toEqual({'*':['c','a','b'],'project:Loja':['c','b','a']})
  await page.locator('nav button').first().click()
  await tab.click()
  await expect(list).toHaveText(['Caio','Ana','Bia'])
  await grip('Caio').press('ArrowDown')
  await expect(list).toHaveText(['Ana','Caio','Bia'])
  await grip('Caio').press('ArrowDown')
  await expect(list).toHaveText(['Ana','Bia','Caio'])
  await page.getByLabel('Filtrar saldo').focus()
  for(const key of ['Space','ArrowDown','Enter'])await page.keyboard.press(key)
  await expect(list).toHaveText(['Ana','Caio'])
  await grip('Ana').dragTo(grip('Caio'))
  await expect(list).toHaveText(['Caio','Ana'])
  expect(await page.evaluate(()=>(window as any).savedOrder['*'])).toEqual(['c','b','a'])
  await page.evaluate(()=>{(window as any).failSave=true})
  await grip('Caio').dragTo(grip('Ana'))
  await expect(page.getByRole('status').filter({hasText:'Falha ao salvar'})).toBeVisible()
  await expect(list).toHaveText(['Caio','Ana'])
})

test('Integrações mostra turnos ativos e acompanha troca de conta',async({page})=>{
  await page.addInitScript(()=>{
    let installed=false
    const accounts=[{id:'a',label:'Estúdio',name:'ana@example.test'},{id:'b',label:'Equipe',name:'bia@example.test'}]
    window.desktop={platform:'wry',async invoke(action){
      if(action==='state')return {threshold:80,connected:false,view:{page:7}}
      if(action==='library')return {accounts,projects:[]}
      if(action==='activeAgents')return [
        {client:'Orca',...(window as any).wait,account:(window as any).nextAccount||'a',session:'01234567-abcdef-123456',model:'gpt-5.4',started:1},
        {client:'Codex Desktop',account:'b',session:'11223344-abcdef-345678',model:'gpt-5.4-mini',started:2}]
      if(action==='installOrca')installed=true
      if(action==='orcaStatus'||action==='installOrca')return {
        command:'/home/demo/.local/share/vibegateway-native/orca/vibegateway-orca',installed,reserved:1
      }
      return {}
    }}
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  await expect(page.getByRole('heading',{name:'Integrações'})).toBeVisible()
  await expect(page.locator('nav').getByText('Agentes',{exact:true})).toHaveCount(0)
  await page.getByRole('button',{name:'Instalar integração'}).click()
  await expect(page.getByLabel('Comando do Orca')).toHaveValue(/\/vibegateway-orca$/)
  const rows=page.locator('.live tbody tr')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toContainText('Estúdio')
  await expect(rows.last()).toContainText('gpt-5.4-mini')
  await page.getByText('Configurar integração').click()
  await page.screenshot({path:'test-results/integrations.png',fullPage:true})
  await page.evaluate(()=>{(window as any).wait={retryAt:Date.now()+15000,offline:true}})
  await expect(rows.first()).toContainText('Aguardando reabertura do Orca')
  await expect(rows.first()).not.toContainText('Estúdio')
  await page.evaluate(()=>{(window as any).wait.offline=false})
  await expect(rows.first()).toContainText('Nova verificação em')
  await page.evaluate(()=>{(window as any).wait={};(window as any).nextAccount='b'})
  await expect(rows.first()).toContainText('Equipe')
  await expect(rows.first()).toContainText('01234567')
})
