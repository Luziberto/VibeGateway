import { test, expect, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'

test.use({ launchOptions: { executablePath: process.env.CHROMIUM } })
const editor = execFileSync('python3', ['-IB', '-c',
  "import runpy; print(runpy.run_path('native/src/draft.py')['EDITOR'])"], {encoding:'utf8'})
const apply = (page: Page, draft?: unknown) =>
  page.evaluate(editor + '(' + JSON.stringify({id:'A', token:'test', draft}) + ')')
async function openEditor(page: Page, id: string, html: string) {
  await page.setContent(`<main data-app-shell-active-page="true">
    <div data-above-composer-conversation-id="${id}"></div>
    <div data-composer-placement="thread"><div contenteditable="true" data-codex-composer="true">${html}</div></div>
    </main>`)
}
test('preserva outro rascunho, recusa a conversa errada e não duplica texto', async ({page}) => {
  await openEditor(page,'A','<p>ação 🚀</p>')
  const draft = await apply(page)
  expect(draft).toMatchObject({text:'ação 🚀'})
  await openEditor(page,'B','<p><br></p>')
  expect(await apply(page,draft)).toBe(false)
  await expect(page.locator('p')).toHaveText('')
  await openEditor(page,'A','<p>outro texto</p>')
  expect(await apply(page,draft)).toBe(false)
  await expect(page.locator('p')).toHaveText('outro texto')
  await openEditor(page,'A','<p>ação 🚀</p>')
  expect(await apply(page,draft)).toBe(true)
  await expect(page.locator('p')).toHaveText('ação 🚀')
})
test('adia a troca quando há conteúdo não textual ou editor ambíguo', async ({page}) => {
  await openEditor(page,'A','<p>texto <span contenteditable="false">referência</span></p>')
  expect(await apply(page)).toBe(false)
  await openEditor(page,'A','<p>texto</p>')
  await page.evaluate(()=>{const el=document.querySelector('div[contenteditable]')!;el.after(el.cloneNode(true))})
  expect(await apply(page)).toBe(false)
})

test('anexos respeitam a ordem e recusam conflito ou repetição',async({page})=>{
  await openEditor(page,'A','<p>teste</p>')
  await page.evaluate(()=>{
    const root=document.querySelector('[data-composer-placement]')!
    root.setAttribute('data-codex-composer-root','')
    root.insertAdjacentHTML('afterbegin','<div data-composer-attachments-row><div aria-label="file.txt"></div><div aria-label="pasta"></div></div>')
  })
  const d=await apply(page) as {items:{name:string}[]}
  expect(d.items.map(x=>x.name)).toEqual(['file.txt','pasta'])
  await page.evaluate(()=>document.querySelector('[data-codex-composer]')!.removeAttribute('data-vg-draft'))
  expect(await apply(page,{...d,items:d.items.slice().reverse()})).toBe(false)
  expect(await apply(page,d)).toBe(true)
})
