import { test, expect } from '@playwright/test'
import {resolve} from 'node:path'

test.use({launchOptions:{executablePath:process.env.CHROMIUM}})
test('external accounts require explicit activation and support model discovery',async({page})=>{
  await page.route('http://localhost/**',route=>{
    const path=new URL(route.request().url()).pathname
    return route.fulfill({path:resolve('dist',path==='/'?'index.html':path.slice(1))})
  })
  await page.addInitScript(()=>{
    const rows:any[]=[]
    Object.assign(window,{desktop:{platform:'wry',async invoke(action:string,data:any={}){
      if(action==='state')return {language:'en',threshold:80,connected:false}
      if(action==='library')return {accounts:[],projects:[]}
      if(action==='libraryAccounts'||action==='activeAgents')return []
      if(action==='profileQuotas')return {rows:[]}
      if(action==='providerFolder')return '/tmp/project'
      if(action==='providers'){
        if(data.op==='add')rows.push({...data,id:'one',enabled:false,usage:{count:0}})
        if(data.op==='toggle')rows[0].enabled=!rows[0].enabled
        if(data.op==='models')return {models:['one','two']}
        if(data.op==='model')rows[0].model=data.model
        if(data.op==='remove')rows.pop()
        return structuredClone({rows})
      }
      return {}
    }}})
  })
  await page.emulateMedia({colorScheme:'dark'})
  await page.goto('http://localhost/')
  await page.getByText('Integrations',{exact:true}).first().click()
  const panel=page.locator('.providers')
  const button=(name:string)=>panel.getByRole('button',{name,exact:true})
  async function checkLayout(state:string){
    for(const width of [1500,780,390]){
      await page.setViewportSize({width,height:920})
      await expect.poll(()=>panel.evaluate(el=>{
        const box=el.getBoundingClientRect()
        return [...el.querySelectorAll('button')].every(b=>{
          const rect=b.getBoundingClientRect()
          return b.scrollHeight<=b.clientHeight+1 && b.scrollWidth<=b.clientWidth+1 &&
            rect.left>=box.left && rect.right<=box.right+1 && rect.bottom<=box.bottom+1
        })
      })).toBe(true)
      if(process.env.VG_SCREENSHOTS)await panel.screenshot({path:'/tmp/vg44-'+state+'-'+width+'.png'})
    }
  }
  await checkLayout('closed')
  await button('Add provider').click()
  await checkLayout('open')
  await button('Choose folder').click()
  await panel.getByLabel('Account name').fill('Local')
  await panel.getByLabel('Quota group').fill('machine')
  await panel.getByPlaceholder('model-id').fill('one')
  await button('Save as disabled').click()
  await checkLayout('saved')
  await button('Activate').click()
  await expect(button('Disable')).toBeVisible()
  await button('Fetch models').click()
  await panel.locator('article select').selectOption('two')
  await expect(panel.locator('strong')).toContainText('two')
  await button('Remove').click()
  await button('Confirm removal').click()
  await expect(panel.locator('article')).toHaveCount(0)
})
