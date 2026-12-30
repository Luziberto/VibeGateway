window.addEventListener('error', (e) =>
  window.ipc.postMessage(JSON.stringify({ action: 'test', error: String(e.message) })),
)
window.addEventListener('load', async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms))
  try {
    await wait(800)
    const state = await window.desktop.invoke('state')
    const rows = document.querySelectorAll('.session').length
    if (!document.querySelector('.desktop')) throw Error('Vue não iniciou')
    if (state.liveTest) {
      if (!state.connected) {
        document.querySelector('.connection').click()
        await wait(100)
        document.querySelector('.local-monitor .primary').click()
      }
      for (
        let i = 0;
        i < 100 && !document.querySelector('.connection').textContent.includes(document.documentElement.lang === 'en' ? 'Local Codex' : 'Codex local');
        i++
      )
        await wait(100)
      if (!document.querySelector('.connection').textContent.includes(document.documentElement.lang === 'en' ? 'Local Codex' : 'Codex local'))
        throw Error('Sem conexão')
      const latest = await window.desktop.invoke('snapshot')
      if (latest.sessions.length) throw Error('O monitor carregou conversas')
      await window.desktop.invoke('test', {
        result: 'connected',
        count: latest.sessions.length,
        limits: latest.limits.length,
      })
    }
    if (rows || document.querySelector('textarea,dialog,.chat,.library')) throw Error('Chats no painel')
    if (state.view?.page === 4) {
      if (!document.querySelector('.desktop-heading')) throw Error('Preferências não restauradas')
      if (!state.liveTest && (state.language !== 'es' || document.querySelector('#language')?.value !== 'es'))
        throw Error('Idioma não restaurado')
      await window.desktop.invoke('test', { result: 'restored' })
    } else {
      if (!state.liveTest) {
        if (!document.querySelector('.summary')) throw Error('Dashboard ausente')
        const selected = await window.desktop.invoke('selectClient', {profile:'test'})
        if (selected.clientProfile !== 'test') throw Error('Perfil incorreto')
        let blocked = false
        try { await window.desktop.invoke('selectClient', {profile:'../outside'}) }
        catch { blocked = true }
        if (!blocked) throw Error('Perfil desconhecido aceito')
        await window.desktop.invoke('selectClient', {profile:''})
      }
      document.querySelector('.bottom .navitem').click()
      await wait(200)
      if (!state.liveTest) {
        const language = document.querySelector('#language')
        if (language.value !== 'en') throw Error('Idioma inicial incorreto')
        language.value = 'es'
        language.dispatchEvent(new Event('change'))
        await wait(100)
        document.querySelector('.settings .primary').click()
        await wait(300)
        if ((await window.desktop.invoke('state')).language !== 'es') throw Error('Idioma não salvo')
      }
      await window.desktop.invoke('test', { result: 'ready', rows, tray: state.tray })
    }
  } catch (e) {
    window.ipc.postMessage(JSON.stringify({ action: 'test', error: String(e) }))
  }
})
