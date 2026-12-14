const { app, BrowserWindow, BrowserView, ipcMain } = require('electron');
const path = require('path');

const HIVEDECK_URL = process.env.HIVEDECK_URL || 'https://hivedeck.perch-kingsnake.ts.net:8443';
let win;
let deckView;
let webView;
let inspectEnabled = false;

function layout() {
  if (!win || !deckView || !webView) return;
  const [w, h] = win.getContentSize();
  const top = 52;
  const split = Math.floor(w * 0.55);
  deckView.setBounds({ x: 0, y: top, width: split, height: h - top });
  webView.setBounds({ x: split, y: top, width: w - split, height: h - top });
}

function sendState() {
  if (!win) return;
  win.webContents.send('browser:state', {
    url: webView?.webContents.getURL() || '',
    title: webView?.webContents.getTitle() || '',
    canGoBack: webView?.webContents.canGoBack() || false,
    canGoForward: webView?.webContents.canGoForward() || false,
    inspectEnabled,
  });
}

function createWindow() {
  win = new BrowserWindow({
    width: 1500,
    height: 900,
    backgroundColor: '#0a0a0a',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  deckView = new BrowserView({
    webPreferences: {
      preload: path.join(__dirname, 'deck-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  webView = new BrowserView({
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.addBrowserView(deckView);
  win.addBrowserView(webView);

  deckView.webContents.loadURL(HIVEDECK_URL);
  webView.webContents.loadURL('https://example.com');

  webView.webContents.setWindowOpenHandler(({ url }) => { webView.webContents.loadURL(url); return { action: 'deny' }; });

  // Deck view guards: the web app stays on its own origin (plus auth
  // redirects); anything else opens in the companion browser pane instead
  // of silently navigating the privileged deck view away.
  deckView.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) webView.webContents.loadURL(url);
    return { action: 'deny' };
  });
  deckView.webContents.on('will-navigate', (event, url) => {
    try {
      const target = new URL(url);
      const home = new URL(HIVEDECK_URL);
      const isAuthHost = /(^|\.)clerk\.(dev|com)$/.test(target.hostname);
      if (target.origin !== home.origin && !isAuthHost && target.protocol !== 'about:') {
        event.preventDefault();
        webView.webContents.loadURL(url);
      }
    } catch {
      event.preventDefault();
    }
  });
  webView.webContents.on('will-navigate', (event, url) => {
    if (!/^https?:\/\//i.test(url) && !url.startsWith('about:')) event.preventDefault();
  });

  webView.webContents.on('did-navigate', sendState);
  webView.webContents.on('did-navigate-in-page', sendState);
  webView.webContents.on('page-title-updated', sendState);
  webView.webContents.on('did-finish-load', sendState);

  win.loadFile('shell.html');
  win.on('resize', layout);
  win.webContents.on('did-finish-load', () => { layout(); sendState(); });
}

async function toggleInspect() {
  if (!webView) return;
  inspectEnabled = !inspectEnabled;
  if (inspectEnabled) {
    await webView.webContents.executeJavaScript(`
      (() => {
        if (window.__hdInspector) return;
        const box = document.createElement('div');
        box.style.cssText='position:fixed;z-index:2147483647;pointer-events:none;border:2px solid #22c55e;background:rgba(34,197,94,.12);display:none';
        document.documentElement.appendChild(box);
        const label = document.createElement('div');
        label.style.cssText='position:fixed;z-index:2147483647;pointer-events:none;font:12px monospace;background:#111;color:#fff;padding:2px 6px;border:1px solid #22c55e;display:none;max-width:60vw;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
        document.documentElement.appendChild(label);
        const selFor = (el) => { if (!el || el===document.body) return 'body'; if (el.id) return '#'+CSS.escape(el.id); let s=el.tagName.toLowerCase(); if (el.classList.length) s += '.'+[...el.classList].slice(0,2).map(c=>CSS.escape(c)).join('.'); return s; };
        const over = (e) => { const el=e.target; if(!el||el===box||el===label) return; const r=el.getBoundingClientRect(); box.style.display='block'; box.style.left=r.left+'px'; box.style.top=r.top+'px'; box.style.width=r.width+'px'; box.style.height=r.height+'px'; label.style.display='block'; label.style.left=r.left+'px'; label.style.top=Math.max(0,r.top-24)+'px'; label.textContent=selFor(el); };
        const click = (e) => { e.preventDefault(); e.stopPropagation(); const el=e.target; const r=el.getBoundingClientRect(); window.__hdPicked = { selector: selFor(el), tag: el.tagName.toLowerCase(), text: (el.innerText||'').slice(0,300), outerHTML: (el.outerHTML||'').slice(0,1200), box:{x:r.x,y:r.y,width:r.width,height:r.height} }; label.textContent='Picked: '+selFor(el); };
        window.__hdInspector = { box, label, over, click };
        document.addEventListener('mouseover', over, true);
        document.addEventListener('click', click, true);
      })();
    `);
  } else {
    await webView.webContents.executeJavaScript(`
      (() => { const i=window.__hdInspector; if(!i) return; document.removeEventListener('mouseover', i.over, true); document.removeEventListener('click', i.click, true); i.box.remove(); i.label.remove(); delete window.__hdInspector; })();
    `).catch(()=>{});
  }
  sendState();
}

// Local Ollama probe (read-only): used by the toolbar chip and available to
// the deck via the bridge so the companion can report/guide local-model
// setup instead of the user discovering failures inside agent runs.
async function ollamaStatus() {
  const base = (process.env.HIVEDECK_OLLAMA_URL || 'http://127.0.0.1:11434').replace(/\/$/, '');
  const contextLengthEnv = process.env.OLLAMA_CONTEXT_LENGTH || null;
  try {
    const res = await fetch(`${base}/api/tags`, { signal: AbortSignal.timeout(2500) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const models = Array.isArray(data.models) ? data.models.map((m) => m.name).filter(Boolean) : [];
    return { running: true, models, contextLengthEnv, base };
  } catch (err) {
    return { running: false, models: [], contextLengthEnv, base, error: String(err?.message || err) };
  }
}

ipcMain.handle('browser:navigate', async (_e, url) => {
  let target = String(url || '').trim();
  if (!/^https?:\/\//i.test(target)) target = 'https://' + target;
  await webView.webContents.loadURL(target);
  return { ok: true };
});
ipcMain.handle('browser:back', () => { if (webView.webContents.canGoBack()) webView.webContents.goBack(); });
ipcMain.handle('browser:forward', () => { if (webView.webContents.canGoForward()) webView.webContents.goForward(); });
ipcMain.handle('browser:reload', () => webView.webContents.reload());
ipcMain.handle('browser:toggleInspect', async () => { await toggleInspect(); return { inspectEnabled }; });
ipcMain.handle('browser:getPicked', async () => {
  return await webView.webContents.executeJavaScript('window.__hdPicked || null').catch(() => null);
});

// Desktop companion bridge (deck web app + toolbar). Allowlisted channels
// only; the deck never gets generic ipcRenderer access.
ipcMain.handle('desktop:info', async () => ({
  app: 'hivedeck-desktop',
  version: app.getVersion(),
  platform: process.platform,
  deckUrl: HIVEDECK_URL,
  ollamaEnvHint: 'OLLAMA_CONTEXT_LENGTH=32768 (user env, then restart Ollama) — see desktop/README.md',
}));
ipcMain.handle('browser:open', async (_e, url) => {
  let target = String(url || '').trim();
  if (!target) return { ok: false, error: 'url is required' };
  if (!/^https?:\/\//i.test(target)) target = 'https://' + target;
  await webView.webContents.loadURL(target);
  layout();
  sendState();
  return { ok: true, url: webView.webContents.getURL() };
});
ipcMain.handle('desktop:ollamaStatus', async () => ollamaStatus());

app.whenReady().then(createWindow);
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
