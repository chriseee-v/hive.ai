// Run: node --test bridge-server.test.js   (from the desktop/ directory)
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { createBridgeServer } = require('./bridge-server.js');

const calls = [];
const handlers = {
  getState: async () => ({ url: 'https://example.com/', title: 'Example', canGoBack: false }),
  deckState: async () => ({ active: true, url: 'https://deck.hivedeck.online/today', clerkLoaded: true, clerkSession: false }),
  deckCookies: async () => ({ cookies: [{ name: '__session', domain: 'clerk.hivedeck.online', expires: 123 }] }),
  deckExec: async (script) => { calls.push(['deckExec', script]); return { result: 42 }; },
  deckClearAuth: async () => { calls.push(['deckClearAuth']); return { ok: true }; },
  ollamaStatus: async () => ({ running: true, models: ['qwen3.5:2b'] }),
  openBrowser: async (url) => { calls.push(['open', url]); return { ok: true, url }; },
  togglePane: async () => { calls.push(['toggle']); return { browserVisible: true }; },
  screenshot: async () => ({ mime: 'image/png', base64: 'AAAA' }),
  click: async (body) => { calls.push(['click', body]); return { ok: true }; },
  type: async (body) => { calls.push(['type', body]); return { ok: true }; },
  inspect: async (body) => { calls.push(['inspect', body]); return { html: '<body>hi</body>', text: 'hi' }; },
};

let bridge;
let base;
const TOKEN = 'test-token-123';
const auth = { 'x-hivedeck-desktop-token': TOKEN, 'Content-Type': 'application/json' };

before(async () => {
  bridge = createBridgeServer(handlers, TOKEN);
  const info = await bridge.listen(0);
  base = `http://127.0.0.1:${info.port}`;
});

after(async () => {
  await bridge.close();
});

test('rejects requests without the token', async () => {
  const res = await fetch(`${base}/health`);
  assert.equal(res.status, 401);
});

test('health returns browser + ollama state with token', async () => {
  const res = await fetch(`${base}/health`, { headers: auth });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.ok, true);
  assert.equal(body.browser.title, 'Example');
  assert.deepEqual(body.ollama.models, ['qwen3.5:2b']);

  const deck = await (await fetch(`${base}/deck/state`, { headers: auth })).json();
  assert.equal(deck.clerkLoaded, true);
  assert.equal(deck.clerkSession, false);

  const execRes = await fetch(`${base}/deck/exec`, {
    method: 'POST', headers: auth, body: JSON.stringify({ script: '1+1' }),
  });
  assert.equal(execRes.status, 200);
  assert.equal((await execRes.json()).result, 42);

  const clearRes = await fetch(`${base}/deck/clear-auth`, { method: 'POST', headers: auth, body: '{}' });
  assert.equal(clearRes.status, 200);
  assert.equal((await clearRes.json()).ok, true);

  const cookies = await (await fetch(`${base}/deck/cookies`, { headers: auth })).json();
  assert.equal(cookies.cookies[0].name, '__session');
});

test('browser open/click/type/inspect route to handlers', async () => {
  let res = await fetch(`${base}/browser/open`, {
    method: 'POST', headers: auth, body: JSON.stringify({ url: 'https://www.youtube.com' }),
  });
  assert.equal(res.status, 200);
  assert.deepEqual(calls.at(-1), ['open', 'https://www.youtube.com']);

  res = await fetch(`${base}/browser/click`, {
    method: 'POST', headers: auth, body: JSON.stringify({ text: 'Sign in' }),
  });
  assert.equal(res.status, 200);
  assert.deepEqual(calls.at(-1), ['click', { text: 'Sign in' }]);

  res = await fetch(`${base}/browser/type`, {
    method: 'POST', headers: auth, body: JSON.stringify({ text: 'waka waka', press_enter: true }),
  });
  assert.equal(res.status, 200);
  assert.equal(calls.at(-1)[0], 'type');

  res = await fetch(`${base}/browser/toggle`, { method: 'POST', headers: auth, body: '{}' });
  assert.equal(res.status, 200);
  assert.deepEqual((await res.json()).browserVisible, true);
  assert.deepEqual(calls.at(-1), ['toggle']);

  res = await fetch(`${base}/browser/inspect`, {
    method: 'POST', headers: auth, body: JSON.stringify({ selector: 'body' }),
  });
  assert.equal(res.status, 200);
  assert.equal((await res.json()).text, 'hi');
});

test('unknown route 404s and bad JSON 400s', async () => {
  const res = await fetch(`${base}/nope`, { headers: auth });
  assert.equal(res.status, 404);
  const bad = await fetch(`${base}/browser/open`, { method: 'POST', headers: auth, body: '{bad' });
  assert.equal(bad.status, 400);
});
