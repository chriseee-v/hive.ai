p = '/home/ubuntu/t3-proxy/proxy.py'
s = open(p).read()
old = '''    cookie = await ensure_session()
    ticket = ""
    if cookie:
        try:
            async with httpx.AsyncClient(verify=False, timeout=20, headers={"Cookie": cookie}) as c:
                r = await c.post(UPSTREAM + "/api/auth/websocket-ticket", json={})
                if r.status_code == 200:
                    ticket = r.json().get("ticket", "")
        except Exception:
            pass'''
new = '''    cookie = await ensure_session()
    # Prefer the browser's own session cookie (if pairing completed) over the
    # server-side one, since T3's WebSocket auth is tied to the browser session.
    browser_cookie = ""
    for key, value in ws.scope.get("headers", []):
        if key.decode("latin-1").lower() == "cookie":
            browser_cookie = value.decode("latin-1")
    if browser_cookie:
        cookie = browser_cookie
    ticket = ""
    if cookie:
        try:
            async with httpx.AsyncClient(verify=False, timeout=20, headers={"Cookie": cookie}) as c:
                r = await c.post(UPSTREAM + "/api/auth/websocket-ticket", json={})
                if r.status_code == 200:
                    ticket = r.json().get("ticket", "")
                else:
                    print("WS-PROXY ticket POST status=%d" % r.status_code, flush=True)
        except Exception as exc:
            print("WS-PROXY ticket exception: %s" % exc, flush=True)'''
assert old in s, 'anchor not found'
s = s.replace(old, new, 1)
open(p, 'w').write(s)
print('patched')
