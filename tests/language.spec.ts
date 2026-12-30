import { test, expect } from '@playwright/test'
test.use({ locale: 'pt-BR', launchOptions: { executablePath: process.env.CHROMIUM } })

test('English default, live preview and saved desktop language', async ({ page }) => {
  await page.addInitScript(() => {
    Object.assign(window, {desktop: {platform:'wry', async invoke(action:string,data:any={}) {
      if (action==='settings') localStorage.setItem('test.native.lang',data.language)
      if (action==='state'||action==='settings') return {
        threshold:80,connected:false,language:localStorage.getItem('test.native.lang'),
        tray:true,auto:false,packaged:true,notifications:true,alerts:false,background:true
      }
      if (action==='library') return {accounts:[],projects:[]}
      if (action==='bridgeStatus') return {ready:false}
      if (action==='profileQuotas') return {rows:[]}
      if (action==='ssh') return {accounts:[],rules:{},connected:false}
      return {}
    }}})
  })
  await page.goto(process.env.VG_TEST_URL || 'http://127.0.0.1:4173')
  const button = (name:string) => page.getByRole('button',{name,exact:true})
  const select = page.locator('#language')
  await button('Preferences').click()
  await expect(select).toHaveValue('en')
  await expect(page.locator('html')).toHaveAttribute('lang','en')
  await page.screenshot({path:'test-results/preferences-en.png'})
  await select.selectOption('es')
  await expect(page.getByText('Preferencias del panel')).toBeVisible()
  await button('Guardar preferencias').click()
  await expect(page.getByText('Preferencias guardadas')).toBeVisible()
  expect(await page.evaluate(()=>localStorage.getItem('vibegateway.language'))).toBe('es')
  await page.evaluate(()=>localStorage.removeItem('vibegateway.language'))
  await page.reload()
  await button('Preferencias').click()
  await expect(select).toHaveValue('es')
  await select.selectOption('pt-BR')
  await expect(button('Salvar preferências')).toBeVisible()
  await select.selectOption('en')
  await expect(button('Save preferences')).toBeVisible()
  await page.evaluate(()=>{
    localStorage.setItem('vibegateway.language','invalid')
    localStorage.setItem('test.native.lang','invalid')
  })
  await page.reload()
  await button('Preferences').click()
  await expect(select).toHaveValue('en')
})
