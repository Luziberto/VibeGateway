import { test, expect } from '@playwright/test'
import { resolve } from 'node:path'

test('Orca team settings persist independently of integration refresh',async({page})=>{
  await page.route('http://localhost/**',route=>{
    const pathname=new URL(route.request().url()).pathname
    return route.fulfill({path:resolve('dist',pathname==='/'?'index.html':pathname.slice(1))})
  })
  await page.addInitScript(()=>{
    let options={automatic:false,maximum:4,worktrees:true,review:true}
    Object.assign(window,{desktop:{platform:'wry',async invoke(action:string,data:any={}){
      if(action==='state')return {language:'en',threshold:80,connected:false}
      if(action==='library')return {accounts:[],projects:[]}
      if(action==='libraryAccounts'||action==='activeAgents')return []
      if(action==='profileQuotas')return {rows:[]}
      if(action==='providerFolder')return '/tmp/demo'
      if(action==='orcaGoals'){
        if(data.op==='preview')return {mode:'bots'}
        return {goals:[],catalog:{coord:'VG Coordenação',review:'VG Revisão'},policy:data.policy}
      }
      if(action==='orcaTeam'){
        if(data.save)options=JSON.parse(JSON.stringify(data.options))
        return structuredClone(options)
      }
      return {}
    }}})
  })
  await page.goto('http://localhost/')
  const open=async()=>{
    await page.getByText('Integrations',{exact:true}).first().click()
    await page.getByText('Agent teams',{exact:true}).click()
  }
  await open()
  await page.getByText('Orchestration',{exact:true}).click()
  await page.getByRole('button',{name:'Choose project'}).click()
  const goals=page.locator('details.goals')
  await goals.getByText(/Strategy and limits/).click()
  await goals.getByPlaceholder('["npm","test"]').fill('["npm","test"]')
  await goals.getByRole('button',{name:'Save strategy'}).click()
  await expect(goals.getByRole('status')).toBeVisible()
  await goals.getByPlaceholder('Project goal').fill('Objetivo contínuo de pesquisa')
  await goals.getByRole('button',{name:'Preview Orca mode'}).click()
  await expect(goals.getByRole('status')).toHaveText('Bots')
  const team=page.locator('details.team')
  const maximum=team.getByRole('spinbutton')
  const save=team.getByRole('button',{name:'Save team settings'})
  await expect(team.getByRole('checkbox').first()).not.toBeChecked()
  await maximum.fill('9')
  await expect(save).toBeDisabled()
  await maximum.fill('3')
  await team.getByRole('checkbox').first().check()
  await save.click()
  await expect(team.getByRole('status')).toBeVisible()
  await page.getByText('Accounts and quotas',{exact:true}).first().click()
  await open()
  await expect(maximum).toHaveValue('3')
  await expect(team.getByRole('checkbox').first()).toBeChecked()
})
