import { contextBridge, ipcRenderer } from 'electron'
contextBridge.exposeInMainWorld('desktop', {
  invoke: (action: string, data: object = {}) =>
    ipcRenderer.invoke('gateway', action, data).then((result) => {
      if (result.error) throw new Error(result.error)
      return result.value
    }),
  platform: process.platform,
})
