// Preload for the deck (Hivedeck web app) view in the desktop companion.
// Exposes a narrow, allowlisted native bridge as window.hivedeckDesktop.
// The web app can detect companion mode via isDesktopCompanion() in
// frontend/src/lib/desktop.ts. No generic IPC / node access is exposed.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hivedeckDesktop', {
  info: () => ipcRenderer.invoke('desktop:info'),
  browserOpen: (url) => ipcRenderer.invoke('browser:open', url),
  toggleBrowserPane: () => ipcRenderer.invoke('browser:togglePane'),
  ollamaStatus: () => ipcRenderer.invoke('desktop:ollamaStatus'),
  openExternal: (url) => ipcRenderer.invoke('desktop:openExternal', url),
});
