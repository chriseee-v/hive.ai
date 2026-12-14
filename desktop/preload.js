const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('hivedeckBrowser', {
  navigate: (url) => ipcRenderer.invoke('browser:navigate', url),
  back: () => ipcRenderer.invoke('browser:back'),
  forward: () => ipcRenderer.invoke('browser:forward'),
  reload: () => ipcRenderer.invoke('browser:reload'),
  toggleInspect: () => ipcRenderer.invoke('browser:toggleInspect'),
  getPicked: () => ipcRenderer.invoke('browser:getPicked'),
  togglePane: () => ipcRenderer.invoke('browser:togglePane'),
  ollamaStatus: () => ipcRenderer.invoke('desktop:ollamaStatus'),
  desktopInfo: () => ipcRenderer.invoke('desktop:info'),
  onState: (cb) => ipcRenderer.on('browser:state', (_e, state) => cb(state)),
});
