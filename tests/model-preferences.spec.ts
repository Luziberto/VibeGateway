import { test,expect } from '@playwright/test'
test.use({launchOptions:{executablePath:process.env.CHROMIUM}})
test('model settings per profile and inheritance',async({page})=>{
  await page.addInitScript(()=>{
    const account={id:'test-profile',name:'Test',connected:true}
    let values={}
    Object.assign(window,{desktop:{platform:'wry',async invoke(action:string,data:any={}){
      if(action==='state')return {language:'en',threshold:80,connected:false}
      if(action==='library')return {accounts:[account],projects:[]}
      if(action==='libraryAccounts')return [account]
      if(action==='bridgeStatus')return {ready:false}
      if(action==='profileQuotas')return {rows:[]}
      if(action==='ssh')return {accounts:[],rules:{},connected:false}
      if(action==='modelPreferences'&&data.id===account.id){
        if(data.values)values=JSON.parse(JSON.stringify(data.values))
        return {models:{a:{name:'A',efforts:['low','high'],tiers:{priority:'Fast'}},b:{name:'B',efforts:['low'],tiers:{}}},values:{...values}}
      }
      return {}
    }}})
  })
  await page.goto(process.env.VG_TEST_URL||'http://127.0.0.1:4173')
  await page.getByText('Accounts and quotas',{exact:true}).first().click()
  const open=page.getByRole('button',{name:'Model and performance'})
  await open.click()
  const dlg=page.getByRole('dialog')
  const fields=dlg.locator('select')
  await fields.nth(0).selectOption('a')
  await fields.nth(1).selectOption('high')
  await fields.nth(2).selectOption('priority')
  const save=dlg.getByRole('button',{name:/Save/})
  await save.click()
  await open.click()
  await expect(fields.nth(2)).toHaveValue('priority')
  await fields.nth(0).selectOption('b')
  await expect(fields.nth(1).locator('option:checked')).toHaveText('Use client setting')
  await expect(fields.nth(2).locator('option')).toHaveCount(2)
  await dlg.getByText('Use client defaults').click()
  await save.click()
  await open.click()
  await expect(fields.locator('option:checked')).toHaveText(Array(3).fill('Use client setting'))
})
