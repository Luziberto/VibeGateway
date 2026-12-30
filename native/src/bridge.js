;(() => {
  let id = 0
  const pending = new Map()
  window.desktop = Object.freeze({
    platform: 'wry',
    invoke(action, data = {}) {
      return new Promise((resolve, reject) => {
        pending.set(++id, { resolve, reject })
        window.ipc.postMessage(JSON.stringify({ id, action, data }))
      })
    },
  })
  window.receiveNative = ({ id, value, error }) => {
    const call = pending.get(id)
    if (!call) return
    pending.delete(id)
    if (error) call.reject(new Error(error))
    else call.resolve(value)
  }
})()
