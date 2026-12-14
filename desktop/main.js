const { app, BrowserWindow, BrowserView, ipcMain, Menu, Tray, nativeImage, dialog, shell, session } = require('electron');

// Clerk's cross-origin handshake relies on third-party cookies for
// clerk.hivedeck.online; Chromium's third-party-cookie phaseout in
// Electron blocks them and Clerk fails with `authorization_invalid`.
// Opt out of the phaseout (must run before app ready / any window).
app.commandLine.appendSwitch('disable-features', 'ThirdPartyCookiePhaseout,StoragePartitioning');
const { createBridgeServer } = require('./bridge-server.js');
const path = require('path');
const fs = require('node:fs');

// NOTE: deck origin must be a subdomain of hivedeck.online — Clerk's
// production key (frontend API clerk.hivedeck.online) rejects other
// origins (e.g. the *.ts.net Tailscale hostname) with "Production Keys are
// only allowed for domain hivedeck.online", leaving auth hanging.
const HIVEDECK_URL = process.env.HIVEDECK_URL || 'https://deck.hivedeck.online';
const ICON_PATH = path.join(__dirname, 'icon.png');
let win;
let deckView;
let webView;
let inspectEnabled = false;
let browserVisible = false;
let desktopSessionToken = "";
let isQuitting = false;
let tray = null;
let saveTimer = null;

// Persisted window state (bounds + browser pane visibility) in userData.
function appStatePath() {
  return path.join(app.getPath('userData'), 'window-state.json');
}
function loadAppState() {
  try { return JSON.parse(fs.readFileSync(appStatePath(), 'utf8')) || {}; } catch { return {}; }
}
function saveAppState(patch = {}) {
  try {
    const state = { ...loadAppState(), ...patch, browserVisible };
    if (win && !win.isDestroyed()) {
      const b = win.getBounds();
      state.width = b.width; state.height = b.height; state.x = b.x; state.y = b.y;
      state.maximized = win.isMaximized();
    }
    fs.mkdirSync(path.dirname(appStatePath()), { recursive: true });
    fs.writeFileSync(appStatePath(), JSON.stringify(state, null, 2));
  } catch { /* state persistence is best-effort */ }
}
function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => saveAppState(), 250);
}

// Auth-network diagnostics: method/host/path/status only (no headers,
// bodies, or tokens), appended to <userData>/network-auth.log. Survives
// page navigations, unlike in-page fetch logging.
function logAuthNetwork(line) {
  try {
    fs.appendFileSync(path.join(app.getPath('userData'), 'network-auth.log'), `${new Date().toISOString()} ${line}\n`);
  } catch { /* diagnostics are best-effort */ }
}

function layout() {
  if (!win || !deckView || !webView) return;
  const [w, h] = win.getContentSize();
  const top = 52;
  const split = Math.floor(w * 0.6);
  deckView.setBounds({ x: 0, y: top, width: browserVisible ? split : w, height: h - top });
  // Hidden pane must leave the visible area entirely: BrowserViews render
  // in add order (webView on top), so merely widening deckView underneath
  // it leaves the browser visible. Zero-size offscreen bounds hide it.
  webView.setBounds(
    browserVisible
      ? { x: split, y: top, width: w - split, height: h - top }
      : { x: w, y: top, width: 0, height: 0 },
  );
}

function sendState() {
  if (!win) return;
  win.webContents.send('browser:state', {
    url: webView?.webContents.getURL() || '',
    title: webView?.webContents.getTitle() || '',
    canGoBack: webView?.webContents.navigationHistory?.canGoBack() ?? webView?.webContents.canGoBack() ?? false,
    canGoForward: webView?.webContents.navigationHistory?.canGoForward() ?? webView?.webContents.canGoForward() ?? false,
    inspectEnabled,
    browserVisible,
  });
}

function createWindow() {
  const saved = loadAppState();
  browserVisible = !!saved.browserVisible;
  win = new BrowserWindow({
    width: Number(saved.width) || 1500,
    height: Number(saved.height) || 900,
    ...(Number.isFinite(saved.x) ? { x: saved.x } : {}),
    ...(Number.isFinite(saved.y) ? { y: saved.y } : {}),
    title: 'Hivedeck',
    icon: ICON_PATH,
    backgroundColor: '#0a0a0a',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  if (saved.maximized) win.maximize();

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
  deckView.webContents.on('did-finish-load', () => {
    injectDesktopToken();
    void registerWithBackend();
  });

  // Auth popups (Google/GitHub via Clerk) open as proper separate windows
  // sharing the app session, so the Clerk handshake completes in-profile
  // (diverting them to the system browser breaks that handshake).
  app.on('browser-window-created', (_event, child) => {
    child.setSize(560, 720);
    child.center();
    child.setMenuBarVisibility(false);
    child.on('closed', () => {
      try { deckView?.webContents.reload(); } catch { /* deck gone */ }
    });
  });

  deckView.webContents.loadURL(HIVEDECK_URL);
  webView.webContents.loadURL('https://example.com');

  webView.webContents.setWindowOpenHandler(({ url }) => { webView.webContents.loadURL(url); return { action: 'deny' }; });

  // Deck view guards: the web app stays on its own origin (plus auth
  // redirects); anything else opens in the companion browser pane instead
  // of silently navigating the privileged deck view away.
  // Auth hosts: the deployed Clerk instance uses the custom frontend-API
  // domain clerk.hivedeck.online (verified in the built bundle), plus
  // Clerk's *.clerk.dev/*.clerk.com/*.lclclerk.com and Google OAuth.
  // Blocking these made sign-in hang (navigations diverted to the pane).
  const AUTH_HOST_RE = /(^|\.)clerk\.(dev|com)$|(^|\.)lclclerk\.com$|^clerk\.hivedeck\.online$|^accounts\.google\.com$|(^|\.)github\.com$/;
  const isAuthHost = (hostname) => AUTH_HOST_RE.test(hostname);
  // NOTE: do NOT divert Google/GitHub sign-in to the system browser.
  // Clerk's OAuth handshake is bound to the browser profile that created
  // the attempt (cookies/state); completing it in another browser fails
  // with `authorization_invalid` at clerk.hivedeck.online/v1/oauth_callback
  // (verified live). Provider pages load in-app (popup or redirect) and
  // the session persists in the app profile.
  deckView.webContents.setWindowOpenHandler(({ url }) => {
    try {
      const target = new URL(url);
      // Auth flows (Clerk handshake + Google/GitHub providers) must open
      // as real windows sharing the app session: the OAuth handshake
      // talks back to window.opener and validates attempt cookies that
      // only exist in this profile.
      if (isAuthHost(target.hostname)) return { action: 'allow' };
      if (/^https?:$/.test(target.protocol)) webView.webContents.loadURL(target.toString());
    } catch { /* deny malformed popup URLs */ }
    return { action: 'deny' };
  });
  deckView.webContents.on('will-navigate', (event, url) => {
    try {
      const target = new URL(url);
      const home = new URL(HIVEDECK_URL);
      if (target.origin !== home.origin && !isAuthHost(target.hostname) && target.protocol !== 'about:') {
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

  try {
    const authFilter = { urls: ['*://*.clerk.hivedeck.online/*', '*://accounts.google.com/*', '*://github.com/login/*'] };
    session.defaultSession.webRequest.onCompleted(authFilter, (d) => {
      try {
        const u = new URL(d.url);
        logAuthNetwork(`${d.method} ${u.host}${u.pathname} -> ${d.statusCode}`);
      } catch { /* ignore malformed URLs */ }
    });
    session.defaultSession.webRequest.onErrorOccurred(authFilter, (d) => {
      try {
        const u = new URL(d.url);
        logAuthNetwork(`${d.method} ${u.host}${u.pathname} ERROR ${d.error}`);
      } catch { /* ignore malformed URLs */ }
    });
  } catch { /* webRequest unavailable in this Electron build */ }

  webView.webContents.on('did-navigate', sendState);
  webView.webContents.on('did-navigate-in-page', sendState);
  webView.webContents.on('page-title-updated', sendState);
  webView.webContents.on('did-finish-load', sendState);

  win.loadFile('shell.html');
  win.on('resize', () => { layout(); scheduleSave(); });
  win.on('move', scheduleSave);
  win.on('maximize', scheduleSave);
  win.on('unmaximize', scheduleSave);
  // Close button hides to tray; real quit is via tray/menu (isQuitting).
  win.on('close', (event) => {
    if (!isQuitting) {
      event.preventDefault();
      saveAppState();
      win.hide();
    }
  });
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

ipcMain.handle('browser:togglePane', async () => ({ browserVisible: toggleBrowserPane() }));

// Desktop bridge (deck web app + toolbar). Allowlisted channels
// only; the deck never gets generic ipcRenderer access.
ipcMain.handle('desktop:openExternal', async (_e, url) => {
  const target = String(url || '').trim();
  if (!/^https?:\/\//i.test(target)) return { ok: false, error: 'only http(s) URLs can be opened externally' };
  await shell.openExternal(target);
  return { ok: true };
});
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
  browserVisible = true;
  layout();
  sendState();
  saveAppState();
  return { ok: true, url: webView.webContents.getURL() };
});
ipcMain.handle('desktop:ollamaStatus', async () => ollamaStatus());

function toggleBrowserPane() {
  browserVisible = !browserVisible;
  layout();
  sendState();
  saveAppState();
  return browserVisible;
}

function buildAppMenu() {
  const menu = Menu.buildFromTemplate([
    {
      label: 'File',
      submenu: [
        { label: 'Reload deck', accelerator: 'CmdOrCtrl+R', click: () => deckView?.webContents.reload() },
        {
          label: 'Sign in via system browser…',
          click: () => { shell.openExternal(`${HIVEDECK_URL}/desktop-auth`).catch(() => {}); },
        },
        { label: 'Toggle browser pane', accelerator: 'CmdOrCtrl+B', click: () => toggleBrowserPane() },
        {
          label: 'Launch at login',
          type: 'checkbox',
          checked: app.getLoginItemSettings().openAtLogin,
          click: (item) => app.setLoginItemSettings({ openAtLogin: item.checked }),
        },
        { type: 'separator' },
        { label: 'Quit Hivedeck', accelerator: 'CmdOrCtrl+Q', click: () => { isQuitting = true; app.quit(); } },
      ],
    },
    {
      label: 'Go',
      submenu: DECK_TABS.map((tab) => ({ label: tab, click: () => loadDeckTab(tab) })),
    },
    {
      label: 'View',
      submenu: [
        { label: 'Toggle browser pane', click: () => toggleBrowserPane() },
        { label: 'Fullscreen', accelerator: 'F11', click: () => { if (win) win.setFullScreen(!win.isFullScreen()); } },
      ],
    },
    {
      label: 'Help',
      submenu: [
        {
          label: 'About Hivedeck Desktop',
          click: async () => {
            await dialog.showMessageBox(win, {
              type: 'info',
              title: 'About Hivedeck Desktop',
              message: `Hivedeck Desktop ${app.getVersion()}`,
              detail: `Deck: ${HIVEDECK_URL}\nLocal bridge: 127.0.0.1 (see ~/.hivedeck/desktop-bridge.json)`,
            }).catch(() => {});
          },
        },
      ],
    },
  ]);
  Menu.setApplicationMenu(menu);
}

function createTray() {
  if (tray) return;
  try {
    tray = new Tray(nativeImage.createFromPath(ICON_PATH));
  } catch {
    return;
  }
  tray.setToolTip('Hivedeck Desktop');
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Show Hivedeck', click: () => { win?.show(); win?.focus(); } },
    { label: 'Toggle browser pane', click: () => toggleBrowserPane() },
    { type: 'separator' },
    { label: 'Quit', click: () => { isQuitting = true; app.quit(); } },
  ]));
  tray.on('click', () => {
    if (!win) return;
    if (win.isVisible() && win.isFocused()) win.hide();
    else { win.show(); win.focus(); }
  });
}

// Mirror of frontend TABS (hive-provider.tsx) for native tab navigation.
const DECK_TABS = [
  'Swarm', 'Hardware', 'Containers', 'Logs', 'Map', 'Brain', 'Devices',
  'PlayStation', 'Inbox', 'Servers', 'Audit', 'Music', 'Chat', 'Lights',
  'Repos', 'Connect', 'Automations', 'Compute', 'Browser', 'TestTabs',
];
const TAB_ALIASES = { ps: 'PlayStation', playstation: 'PlayStation', testtabs: 'TestTabs' };

function injectDesktopToken() {
  if (!desktopSessionToken || !deckView || deckView.webContents.isDestroyed()) return;
  deckView.webContents
    .executeJavaScript(`window.__HIVEDECK_DESKTOP_TOKEN__ = ${JSON.stringify(desktopSessionToken)}`)
    .catch(() => {});
}

function loadDeckTab(tab) {
  if (!deckView || !DECK_TABS.includes(tab)) return;
  deckView.webContents.loadURL(new URL(`/?tab=${encodeURIComponent(tab)}`, HIVEDECK_URL).toString());
}

function openDeepLink(raw) {
  try {
    const u = new URL(raw);
    const base = new URL(HIVEDECK_URL);
    // System-browser sign-in return: Clerk redirects to
    // hivedeck://auth-callback?<handshake params> after completing OAuth
    // in the system browser. Replay the params on the deck origin root so
    // ClerkJS exchanges the handshake and establishes the session here.
    if (u.hostname === 'auth-callback' || u.pathname.includes('auth-callback')) {
      try {
        const hashKeys = [...new URLSearchParams(u.hash.replace(/^#/, '')).keys()].join(',');
        logAuthNetwork(`deeplink auth-callback params=${[...u.searchParams.keys()].join(',')} hashParams=${hashKeys}`);
      } catch { /* diagnostics only */ }
      // ClerkJS does not exchange a handshake token loaded on the app
      // origin. The token must be redeemed at Clerk's handshake endpoint
      // (top-level navigation sets the __session cookie for Clerk's
      // domain in this profile), which then redirects back to the deck.
      const handshakeToken =
        u.searchParams.get('__clerk_handshake') || u.searchParams.get('handshake') || '';
      const target = handshakeToken
        ? new URL('https://clerk.hivedeck.online/v1/client/handshake')
        : new URL('/', base.origin);
      if (handshakeToken) {
        target.searchParams.set('handshake', handshakeToken);
        target.searchParams.set('redirect_url', new URL('/', base.origin).toString());
      } else {
        target.search = u.search;
        target.hash = u.hash;
      }
      if (deckView) {
        win?.show();
        deckView.webContents.loadURL(target.toString());
      }
      return;
    }
    // Fallback token transfer from the /desktop-auth page (system browser
    // signed-in state): inject as the deck's fallback identity token.
    if (u.hostname === 'auth-token' || u.pathname.includes('auth-token')) {
      const token = u.searchParams.get('token') || '';
      if (token) {
        desktopSessionToken = token;
        injectDesktopToken();
        win?.show();
        win?.focus();
      }
      return;
    }
    // hivedeck://swarm | hivedeck://brain | hivedeck://browser?url=https://…
    const hostTab = u.hostname.toLowerCase();
    const tab = DECK_TABS.find((t) => t.toLowerCase() === hostTab) || TAB_ALIASES[hostTab];
    if (tab === 'Browser' && u.searchParams.get('url')) {
      browserVisible = true;
      layout();
      webView?.webContents.loadURL(u.searchParams.get('url'));
      loadDeckTab('Browser');
      return;
    }
    if (tab) {
      loadDeckTab(tab);
      return;
    }
    const target = new URL(u.pathname.replace(/^\//, ''), base.origin + '/');
    if (target.origin === base.origin && deckView) deckView.webContents.loadURL(target.toString());
  } catch { /* ignore malformed deep links */ }
}

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) app.quit();
app.on('second-instance', (_event, argv) => {
  const url = argv.find((a) => String(a).startsWith('hivedeck://'));
  if (win) {
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  }
  if (url) openDeepLink(url);
});
if (process.defaultApp) {
  app.setAsDefaultProtocolClient('hivedeck', process.execPath, [path.resolve(process.argv[1])]);
} else {
  app.setAsDefaultProtocolClient('hivedeck');
}
app.on('open-url', (event, url) => {
  event.preventDefault();
  openDeepLink(url);
});

// --- Local bridge (127.0.0.1, token file ~/.hivedeck/desktop-bridge.json) ---
// Lets agents/tools running on THIS PC drive the companion browser pane
// (open/inspect/click/type/screenshot). EC2 agents reach it only after the
// hub relay lands — see desktop/README.md.
let bridgeServer = null;

function browserReady() {
  if (!webView || webView.webContents.isDestroyed()) {
    throw Object.assign(new Error('browser pane is not ready'), { statusCode: 503 });
  }
}

function browserState() {
  if (!webView || webView.webContents.isDestroyed()) {
    return { active: false, url: '', title: '', canGoBack: false, canGoForward: false };
  }
  return {
    active: true,
    url: webView.webContents.getURL(),
    title: webView.webContents.getTitle(),
    canGoBack: webView.webContents.navigationHistory?.canGoBack() ?? webView.webContents.canGoBack(),
    canGoForward: webView.webContents.navigationHistory?.canGoForward() ?? webView.webContents.canGoForward(),
    browserVisible,
  };
}

async function bridgeOpenBrowser(url) {
  browserReady();
  let target = String(url || '').trim();
  if (!target) throw Object.assign(new Error('url is required'), { statusCode: 400 });
  if (!/^https?:\/\//i.test(target)) target = 'https://' + target;
  await webView.webContents.loadURL(target);
  browserVisible = true;
  layout();
  sendState();
  return { ok: true, ...browserState() };
}

async function bridgeScreenshot() {
  browserReady();
  const image = await webView.webContents.capturePage();
  return { mime: 'image/png', base64: image.toPNG().toString('base64') };
}

async function bridgeClick(body = {}) {
  browserReady();
  const { selector, text, x, y } = body || {};
  if (typeof x === 'number' && typeof y === 'number') {
    webView.webContents.sendInputEvent({ type: 'mouseMove', x, y });
    webView.webContents.sendInputEvent({ type: 'mouseDown', x, y, button: 'left', clickCount: 1 });
    webView.webContents.sendInputEvent({ type: 'mouseUp', x, y, button: 'left', clickCount: 1 });
    return { ok: true, by: 'coords', x, y };
  }
  const js = `(() => { const sel=${JSON.stringify(selector || '')}; const txt=${JSON.stringify(text || '')}; let el=null; if(sel){ try{ el=document.querySelector(sel); }catch{} } if(!el && txt){ const q=txt.toLowerCase(); el=[...document.querySelectorAll('a,button,[role="button"],input,[tabindex]')].find(e=>((e.innerText||e.value||e.getAttribute('aria-label')||'').toLowerCase().includes(q))); } if(!el) return {ok:false,error:'element not found'}; el.scrollIntoView({block:'center'}); el.click(); return {ok:true, tag:el.tagName, text:(el.innerText||el.value||'').slice(0,200)}; })()`;
  return webView.webContents.executeJavaScript(js);
}

async function bridgeType(body = {}) {
  browserReady();
  const text = String(body.text || '');
  if (!text) throw Object.assign(new Error('text is required'), { statusCode: 400 });
  if (body.selector) {
    const js = `(() => { const el=document.querySelector(${JSON.stringify(String(body.selector))}); if(!el) return false; el.scrollIntoView({block:'center'}); el.focus(); if(el.setSelectionRange){ try{ el.setSelectionRange(el.value.length, el.value.length); }catch{} } return true; })()`;
    const focused = await webView.webContents.executeJavaScript(js).catch(() => false);
    if (!focused) return { ok: false, error: 'selector not found' };
  }
  await webView.webContents.insertText(text);
  if (body.press_enter) {
    webView.webContents.sendInputEvent({ type: 'keyDown', keyCode: 'Enter' });
    webView.webContents.sendInputEvent({ type: 'keyUp', keyCode: 'Enter' });
  }
  return { ok: true };
}

async function bridgeInspect(body = {}) {
  browserReady();
  const selector = String(body.selector || 'body');
  const js = `(() => { const el=document.querySelector(${JSON.stringify(selector)}); if(!el) return {ok:false,error:'selector not found'}; return {ok:true, url:location.href, title:document.title, html:(el.outerHTML||'').slice(0,8000), text:(el.innerText||'').slice(0,4000)}; })()`;
  return webView.webContents.executeJavaScript(js);
}

let bridgeInfo = null;

function tailscaleIp() {
  try {
    const ifs = require('node:os').networkInterfaces();
    for (const list of Object.values(ifs)) {
      for (const n of list || []) {
        if (n.family === 'IPv4' && n.address.startsWith('100.')) return n.address;
      }
    }
  } catch { /* fall through to loopback */ }
  return '127.0.0.1';
}

// Register this companion's bridge with the backend (once signed in) so
// EC2 Swarm agents can drive this app's browser pane via
// /api/desktop-browser/* instead of EC2's headless Playwright.
async function registerWithBackend() {
  if (!bridgeInfo || !deckView || deckView.webContents.isDestroyed()) return;
  try {
    const token = await deckView.webContents.executeJavaScript(
      `(async () => { try { return await window.Clerk?.session?.getToken() || window.__HIVEDECK_DESKTOP_TOKEN__ || null; } catch { return window.__HIVEDECK_DESKTOP_TOKEN__ || null; } })()`,
    );
    if (!token) {
      console.log('[hivedeck-desktop] backend registration skipped: not signed in');
      return;
    }
    const res = await fetch(`${HIVEDECK_URL}/api/desktop/register`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ baseUrl: `http://${bridgeInfo.registerHost || bridgeInfo.host}:${bridgeInfo.port}`, token: bridgeInfo.token }),
    });
    console.log(`[hivedeck-desktop] backend registration: HTTP ${res.status}`);
  } catch (err) {
    console.error('[hivedeck-desktop] backend registration failed:', err?.message || err);
  }
}

async function startBridgeServer() {
  try {
    bridgeServer = createBridgeServer({
      getState: async () => browserState(),
      deckState: async () => {
        if (!deckView || deckView.webContents.isDestroyed()) return { active: false };
        return deckView.webContents.executeJavaScript(`({
          url: location.href,
          title: document.title,
          clerkLoaded: !!window.Clerk,
          clerkSession: !!window.Clerk?.session,
          clerkUser: !!window.Clerk?.user,
          bodyText: (document.body?.innerText || '').slice(0, 400),
        })`);
      },
      deckCookies: async () => {
        const domains = ['clerk.hivedeck.online', 'deck.hivedeck.online'];
        const out = [];
        for (const domain of domains) {
          try {
            const cookies = await session.defaultSession.cookies.get({ domain });
            for (const c of cookies) out.push({ name: c.name, domain: c.domain, expires: c.expirationDate || null });
          } catch { /* domain with no cookie store access */ }
        }
        return { cookies: out };
      },
      deckExec: async (script) => {
        if (!deckView || deckView.webContents.isDestroyed()) {
          throw Object.assign(new Error('deck view is not ready'), { statusCode: 503 });
        }
        if (!String(script || '').trim()) {
          throw Object.assign(new Error('script is required'), { statusCode: 400 });
        }
        return { result: await deckView.webContents.executeJavaScript(String(script)) };
      },
      deckClearAuth: async () => {
        desktopSessionToken = "";
        const origins = ['https://deck.hivedeck.online', 'https://clerk.hivedeck.online'];
        for (const origin of origins) {
          try { await session.defaultSession.clearStorageData({ origin }); } catch { /* best effort per origin */ }
        }
        deckView?.webContents.reload();
        return { ok: true, cleared: origins };
      },
      ollamaStatus: async () => ollamaStatus(),
      openBrowser: bridgeOpenBrowser,
      togglePane: async () => ({ browserVisible: toggleBrowserPane() }),
      screenshot: bridgeScreenshot,
      click: bridgeClick,
      type: bridgeType,
      inspect: bridgeInspect,
    });
    const port = Number(process.env.HIVEDECK_DESKTOP_BRIDGE_PORT || 8799);
    const detectedHost = tailscaleIp();
    // Bind all interfaces when a Tailscale IP exists so loopback (local
    // agents) and Tailscale (EC2 relay) both work; token auth still
    // required on every route. Registration advertises the Tailscale IP.
    const host = process.env.HIVEDECK_DESKTOP_BRIDGE_HOST || (detectedHost !== '127.0.0.1' ? '0.0.0.0' : detectedHost);
    bridgeInfo = await bridgeServer.listen(port, host);
    bridgeInfo.registerHost = detectedHost;
    console.log(`[hivedeck-desktop] local bridge on ${bridgeInfo.host}:${bridgeInfo.port} (token: ~/.hivedeck/desktop-bridge.json)`);
    void registerWithBackend();
    setInterval(() => { void registerWithBackend(); }, 60000);
  } catch (err) {
    console.error('[hivedeck-desktop] local bridge failed to start (app still runs):', err?.message || err);
  }
}

app.on('before-quit', async () => {
  isQuitting = true;
  saveAppState();
  if (bridgeServer) {
    try { await bridgeServer.close(); } catch { /* already closed */ }
  }
});

app.whenReady().then(() => {
  if (!gotSingleInstanceLock) return;
  buildAppMenu();
  createWindow();
  createTray();
  void startBridgeServer();
});
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
