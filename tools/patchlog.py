p = '/home/ubuntu/t3-proxy/proxy.py'
s = open(p).read()
old = "    try:\n        async with websockets.connect(upstream_url, max_size=None, additional_headers=headers) as upstream:\n            await ws.accept()\n"
new = "    print('WS-PROXY: upstream=%s cookie=%s ticket=%s' % (upstream_url[:80], bool(cookie), bool(ticket)), flush=True)\n    try:\n        async with websockets.connect(upstream_url, max_size=None, additional_headers=headers) as upstream:\n            await ws.accept()\n            print('WS-PROXY: connected to upstream', flush=True)\n"
assert old in s, 'anchor1 not found'
s = s.replace(old, new, 1)
old2 = "    except Exception:\n        pass\n    finally:\n        try:\n            await ws.close()\n        except Exception:\n            pass"
new2 = "    except Exception as exc:\n        print('WS-PROXY ERROR: %s' % exc, flush=True)\n    finally:\n        try:\n            await ws.close()\n        except Exception:\n            pass"
assert old2 in s, 'anchor2 not found'
s = s.replace(old2, new2, 1)
open(p, 'w').write(s)
print('logging added')
