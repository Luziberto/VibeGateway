// Opt-in integration check. Only the synthetic thread receives prompts.
import {ws as WebSocket} from '../node_modules/playwright-core/lib/utilsBundle.js'
import {spawn,execFileSync} from 'node:child_process'
import {Duplex} from 'node:stream'
import {once} from 'node:events'
import {randomBytes} from 'node:crypto'
import {mkdtempSync, mkdirSync, symlinkSync, readFileSync, writeFileSync, rmSync} from 'node:fs'
import {resolve, join} from 'node:path'
import {tmpdir, homedir} from 'node:os'
import assert from 'node:assert/strict'
const {VG_TEST_SOURCE:a,VG_TEST_TARGET:b,VG_TEST_EMPTY:empty,VG_TEST_HISTORY:history}=process.env
assert(a && b && a!==b && empty && history)
const tmp=mkdtempSync(join(tmpdir(),'vg-managed-'))
const data=join(tmp,'vibegateway-native'), central=join(data,'ssh/debian-local/central')
mkdirSync(central,{recursive:true})
const bridge=resolve(process.env.VIBE_TEST_BRIDGE||'native/target/release/vibegateway-bridge')
const env={...process.env,XDG_DATA_HOME:tmp,PATH:tmp+':'+process.env.PATH}
const setup=JSON.parse(execFileSync(bridge,['--ssh-integration'],{env,input:JSON.stringify({enabled:true})}))
assert.equal(setup.managedEnabled,true)
const target=readFileSync(join(central,'managed-target'),'utf8')
const read=p=>JSON.parse(readFileSync(p))
const accounts=read(join(process.env.XDG_DATA_HOME||join(homedir(),'.local/share'),'vibegateway-native/library.json')).accounts.filter(x=>[a,b,empty].includes(x.id)&&x.connected)
assert.equal(accounts.length,3)
writeFileSync(join(data,'library.json'),JSON.stringify({accounts}))
// The retired per-host file deliberately disagrees with the workstation.
writeFileSync(join(central,'failover.json'),JSON.stringify({'*':[b,a,empty],'/tmp':[b,a,empty]}))
const order=keys=>writeFileSync(join(data,'failover.json'),JSON.stringify({'*':[empty,a,b],...(keys?{'project:Teste SSH':keys}:{})}))
order()
env.CODEX_HOME=tmp
execFileSync('python3',['-I','-c',`
import json,sqlite3,sys
db=sqlite3.connect(sys.argv[1])
db.execute("create table settings(scope,key,value)")
for key,rows in [
 ('codex-managed-remote-connections',[dict(hostId='test',alias='debian-local')]),
 ('remote-projects',[dict(id='tmp',hostId='test',remotePath='/tmp',label='Teste SSH')])]:
 db.execute("insert into settings values ('global',?,?)",(key,json.dumps(rows)))
db.commit()
`,join(tmp,'.codex-global-state.sqlite')])
mkdirSync(join(central,'managed'),{recursive:true})
writeFileSync(join(central,'managed/verify-once.json'),JSON.stringify({thread:history,created:Date.now()/1000}))
symlinkSync(bridge,join(tmp,'ssh'))
// Desktop may pass a bare pinned IP even for a configured user@host.
const tunnelHost=process.argv.includes('--bare-ip') ? target.split('@').at(-1) : target
const child=spawn('ssh',['-T','-o','BatchMode=yes',tunnelHost,`sh -c 'CODEX_REMOTE_PAYLOAD=1; printf VGmarker && exec codex app-server proxy'`],{env,stdio:['pipe','pipe','inherit']})
const timeout=setTimeout(()=>{child.kill();process.exitCode=1},150000)
try {
  await Promise.race([once(child.stdout,'readable'),once(child,'exit').then(()=>{throw Error('SSH exited')})])
  assert.equal(child.stdout.read(8)?.toString(),'VGmarker')
  const stream=Duplex.from({readable:child.stdout,writable:child.stdin})
  const ws=new WebSocket('ws://localhost/',{createConnection:()=>stream})
  await once(ws,'open')
  ws.on('close',()=>{for(const p of pending.values())p.reject(Error('SSH closed'))
    done?.({})})
  const pending=new Map()
  let seq=0,answer='',done
  ws.on('message',buf=>{
    const m=JSON.parse(buf)
    if(m.id && pending.has(m.id)) {
      const {resolve,reject}=pending.get(m.id)
      pending.delete(m.id)
      if(m.error)reject(Error(m.error.message))
      else resolve(m.result)
    }else if(m.method==='item/completed'&&m.params.item.type==='agentMessage') answer=m.params.item.text.trim()
    else if(m.method==='turn/completed')done(m.params)
    else if(m.method==='error')console.log('error',m.params.error.codexErrorInfo)
  })
  function call(method,params) {
    return new Promise((resolve,reject)=>{
      pending.set(++seq,{resolve,reject})
      ws.send(JSON.stringify({id:seq,method,params}))
    })
  }
  await call('initialize',{clientInfo:{name:'vibegateway',version:'0.48.3'},capabilities:{experimentalApi:true}})
  ws.send(JSON.stringify({method:'initialized'}))
  console.log('initialized')
  const old=await call('thread/read',{threadId:history,includeTurns:false})
  assert.equal(old.thread.id,history)
  console.log('existing history readable')
  assert.equal((await call('getAuthStatus',{includeToken:true})).authToken,null)
  const check=join(central,'managed/verification.json')
  for(let i=0;i<300;i++){
    try {read(check);break} catch(e){if(e.code!=='ENOENT')throw e}
    await new Promise(resolve=>setTimeout(resolve,200))
  }
  const result=read(check)
  assert.deepEqual(result.checked,[empty,a])
  assert(result.readable && result.empty>0 && result.different && result.selected===a)
  console.log('read-only check: skipped exhausted primary and verified same history on reserve')
  if(process.argv.includes('--turns')){
    const {thread}=await call('thread/start',{cwd:'/tmp',approvalPolicy:'never',sandbox:'read-only',ephemeral:false})
    console.log('synthetic thread',thread.id)
    const code=randomBytes(4).toString('hex')
    for(const [key,text] of [[a,'Responda somente '+code],[b,'Qual foi o código da primeira mensagem? Responda apenas o código.'],[a,'Repita apenas o código da primeira mensagem.']]){
      order(key===b?[empty,b,a]:null)
      answer=''
      const completion=new Promise(r=>done=r)
      await call('turn/start',{threadId:thread.id,input:[{type:'text',text:text+' Sem ferramentas.',text_elements:[]}]})
      const result=await completion
      assert.equal(result.threadId,thread.id)
      assert.equal(result.turn.status,'completed')
      assert.equal(read(join(central,'managed/routes.json')).projects['project:Teste SSH'].profile,key)
      assert.equal(answer,code)
      console.log('profile and context OK',key===a?'A':'B')
    }
    await call('thread/archive',{threadId:thread.id})
  }
  ws.close()
  await once(ws,'close')
} finally {
  clearTimeout(timeout)
  child.kill()
  rmSync(tmp,{recursive:true,force:true})
}
