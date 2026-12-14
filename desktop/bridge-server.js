// Local bridge server for the Hivedeck desktop app.
//
// Binds 127.0.0.1 only and requires a per-launch token (header
// `x-hivedeck-desktop-token` or `Authorization: Bearer <token>`). The token
// and port are written to ~/.hivedeck/desktop-bridge.json so local agents
// and tools on this PC can discover and drive the app's browser pane.
//
// This is deliberately NOT reachable from the EC2 backend yet: relaying it
// through the hub (outbound, authenticated) is the next step — see README.
// No CORS headers are sent: the deck web app talks to the companion over
// IPC (deck-preload.js), never directly to this HTTP API.
const http = require('node:http');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const MAX_BODY_BYTES = 64 * 1024;

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) });
  res.end(body);
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY_BYTES) {
        reject(Object.assign(new Error('request body too large'), { statusCode: 413 }));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8').trim();
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        reject(Object.assign(new Error('invalid JSON body'), { statusCode: 400 }));
      }
    });
    req.on('error', reject);
  });
}

function bridgeTokenFile() {
  return path.join(os.homedir(), '.hivedeck', 'desktop-bridge.json');
}

function createBridgeServer(handlers, token) {
  const expected = token || crypto.randomBytes(24).toString('hex');

  const server = http.createServer(async (req, res) => {
    try {
      const presented =
        req.headers['x-hivedeck-desktop-token'] ||
        (req.headers.authorization || '').replace(/^Bearer\s+/i, '');
      if (!presented || presented !== expected) {
        return sendJson(res, 401, { error: 'unauthorized: missing or invalid desktop bridge token' });
      }
      const url = new URL(req.url, 'http://127.0.0.1');
      const route = `${req.method} ${url.pathname}`;

      if (route === 'GET /health') {
        return sendJson(res, 200, {
          ok: true,
          browser: await handlers.getState(),
          ollama: await handlers.ollamaStatus(),
        });
      }
      if (route === 'GET /browser/state') {
        return sendJson(res, 200, await handlers.getState());
      }
      if (route === 'GET /deck/state') {
        return sendJson(res, 200, await handlers.deckState());
      }
      if (route === 'GET /deck/cookies') {
        return sendJson(res, 200, await handlers.deckCookies());
      }
      if (route === 'POST /deck/exec') {
        const body = await readJsonBody(req);
        return sendJson(res, 200, await handlers.deckExec(String(body.script || '')));
      }
      if (route === 'POST /deck/clear-auth') {
        return sendJson(res, 200, await handlers.deckClearAuth());
      }
      if (route === 'POST /browser/toggle') {
        return sendJson(res, 200, await handlers.togglePane());
      }
      if (route === 'POST /browser/open' || route === 'POST /browser/navigate') {
        const body = await readJsonBody(req);
        return sendJson(res, 200, await handlers.openBrowser(String(body.url || '')));
      }
      if (route === 'GET /browser/screenshot') {
        return sendJson(res, 200, await handlers.screenshot());
      }
      if (route === 'POST /browser/click') {
        return sendJson(res, 200, await handlers.click(await readJsonBody(req)));
      }
      if (route === 'POST /browser/type') {
        return sendJson(res, 200, await handlers.type(await readJsonBody(req)));
      }
      if (route === 'POST /browser/inspect') {
        return sendJson(res, 200, await handlers.inspect(await readJsonBody(req)));
      }
      return sendJson(res, 404, { error: `unknown route ${route}` });
    } catch (err) {
      const status = Number(err?.statusCode) || 500;
      return sendJson(res, status, { error: String(err?.message || err) });
    }
  });

  return {
    server,
    token: expected,
    listen(port = 8799, host = '127.0.0.1') {
      return new Promise((resolve, reject) => {
        server.once('error', reject);
        server.listen(port, host, () => {
          const address = server.address();
          const info = { port: address.port, host: address.address, token: expected, updatedAt: new Date().toISOString() };
          try {
            const file = bridgeTokenFile();
            fs.mkdirSync(path.dirname(file), { recursive: true });
            fs.writeFileSync(file, JSON.stringify(info, null, 2) + '\n');
          } catch {
            // Token file is a discovery aid; the in-process token still works
            // for handlers/tests that were given it directly.
          }
          resolve(info);
        });
      });
    },
    close() {
      return new Promise((resolve) => {
        try { fs.unlinkSync(bridgeTokenFile()); } catch { /* already gone */ }
        if (!server.listening) return resolve();
        server.close(() => resolve());
      });
    },
  };
}

module.exports = { createBridgeServer, bridgeTokenFile };
