"""Music on the portal: snapserver (synced playback on every device) fed by a small URL player.

Runs as the container's main process: starts snapserver as a child, holds the snapserver pipe open, and plays a queue of URLs
(YouTube video or playlist, or a direct audio URL) through yt-dlp + ffmpeg into that pipe as 48 kHz 16-bit stereo PCM.
Snapserver encodes it (opus) and sends it to every snapclient with the same clock, so all devices play the same sample together.

Control API for the board only: http://127.0.0.1:1791 (loopback), every call needs "Authorization: Bearer <token>" where the
token is /data/music/token. GET /state, POST /cmd {"op": ...}. Snapserver's own JSON-RPC (tcp 1705) is bound to 127.0.0.1 too;
this file is the only thing that talks to it. Volumes: the board keeps a level per device plus a master; snapserver gets
level * master / 100 for each client, so the master can change without losing each device's balance.
Nothing is downloaded to disk: ffmpeg reads the stream over HTTP and writes PCM into the pipe; yt-dlp's cache goes to /tmp (tmpfs).
"""
import hmac, ipaddress, json, os, queue, signal, socket, subprocess, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

DATA = os.environ.get("MUSIC_DATA", "/data/music")
FIFO = os.environ.get("MUSIC_FIFO", "/tmp/snapfifo")
RPC = (os.environ.get("SNAP_RPC_HOST", "127.0.0.1"), int(os.environ.get("SNAP_RPC_PORT", "1705")))
API = (os.environ.get("MUSIC_API_HOST", "127.0.0.1"), int(os.environ.get("MUSIC_API_PORT", "1791")))
SNAPSERVER = os.environ.get("SNAPSERVER", "snapserver")
MAX_QUEUE = 300
NAMES = {"macmini": "Mac mini", "macbook": "MacBook"}  # snapclient --hostID on the Macs -> the name the board shows
# The android player client yields stream URLs ffmpeg can actually play from
# this host (default/web, android_vr, mweb and web_embedded all 403). Flat
# searches carry no stream URL, so android_vr is safe there and about 2x faster.
# Cache lives on the mounted volume so solved challenges survive restarts.
YTDLP = ["yt-dlp", "--no-warnings", "--cache-dir", "/data/music/ytdlp", "--socket-timeout", "15", "--extractor-args", "youtube:player_client=android"]
SEARCH_YTDLP = ["yt-dlp", "--no-warnings", "--cache-dir", "/data/music/ytdlp", "--socket-timeout", "15", "--extractor-args", "youtube:player_client=android_vr"]
_resolved = {}  # url -> item with a cached _src, warmed by /search
_search_cache = {}  # query -> (timestamp, rows)
# YouTube refuses the portal's datacenter address, so YouTube requests (yt-dlp and ffmpeg) go through the Mac mini's
# music proxy (musicproxy.py, CONNECT to YouTube/Google hosts only). Everything else is fetched by the portal directly.
PROXY = os.environ.get("MUSIC_PROXY", "")
YT_HOSTS = (".youtube.com", ".youtu.be", ".googlevideo.com", ".youtube-nocookie.com", ".ytimg.com")
AUDIO_EXT = (".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wav", ".m3u8", ".pls", ".m3u")


def via_proxy(url):
    if not PROXY:
        return False
    value = (url or "").strip().lower()
    # ytsearch1:... has no hostname, but still hits YouTube and needs the
    # residential proxy — otherwise EC2 gets bot-checked and bestaudio is empty.
    if value.startswith(("ytsearch", "youtube:")):
        return True
    h = "." + (urlparse(url).hostname or "").lower()
    return any(h.endswith(s) for s in YT_HOSTS)


def log(*a): print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


# ---- URL safety: only http(s) to public addresses (the portal must not fetch its own or the tailnet's services for anyone)
def public_url(url):
    if not isinstance(url, str) or not 8 <= len(url) <= 2048 or any(c in url for c in "\r\n\t "): return False
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password: return False
    try: infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError, ValueError): return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if getattr(ip, "ipv4_mapped", None): ip = ip.ipv4_mapped
        if not ip.is_global or ip in ipaddress.ip_network("100.64.0.0/10"): return False
    return bool(infos)


# ---- snapserver JSON-RPC (newline-delimited JSON over TCP)
def rpc(method, params=None, timeout=3.0):
    rid = uuid.uuid4().hex[:8]
    msg = {"id": rid, "jsonrpc": "2.0", "method": method}
    if params is not None: msg["params"] = params
    with socket.create_connection(RPC, timeout=timeout) as s:
        s.sendall((json.dumps(msg) + "\r\n").encode())
        buf, end = b"", time.time() + timeout
        while time.time() < end:
            chunk = s.recv(65536)
            if not chunk: break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try: r = json.loads(line)
                except ValueError: continue
                if isinstance(r, dict) and r.get("id") == rid:
                    if "error" in r: raise RuntimeError(f"snapserver: {r['error']}")
                    return r.get("result")
    raise TimeoutError("snapserver did not answer")


def clients_of(status):
    out = []
    for g in (status or {}).get("server", {}).get("groups", []):
        for c in g.get("clients", []):
            cfg = c.get("config", {}); host = c.get("host", {})
            out.append({"id": c.get("id"), "group": g.get("id"), "connected": bool(c.get("connected")),
                        "name": cfg.get("name") or NAMES.get(c.get("id")) or host.get("name") or c.get("id"),
                        "host": host.get("name"), "os": host.get("os"), "ip": host.get("ip"),
                        "volume": (cfg.get("volume") or {}).get("percent"), "muted": bool((cfg.get("volume") or {}).get("muted")),
                        "latency": cfg.get("latency", 0), "last_seen": (c.get("lastSeen") or {}).get("sec"),
                        "client": (c.get("snapclient") or {}).get("name"), "version": (c.get("snapclient") or {}).get("version")})
    return out


# ---- state
class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.queue = []          # [{id, url, title, duration}]
        self.current = None
        self.status = "stopped"  # stopped | loading | playing | paused
        self.pos_base = 0.0; self.started = 0.0
        self.master = 40; self.levels = {}; self.on = {}; self.trim = {}
        self.error = ""; self.resume = None; self.history = []  # history: songs already played (for "previous"), newest last
        self.load()

    def file(self): return os.path.join(DATA, "state.json")

    def load(self):
        try:
            with open(self.file()) as f: d = json.load(f)
        except (OSError, ValueError): return
        self.queue = [q for q in d.get("queue", []) if isinstance(q, dict) and q.get("url")][:MAX_QUEUE]
        self.master = int(d.get("master", 40)); self.levels = dict(d.get("levels", {})); self.on = dict(d.get("on", {})); self.trim = dict(d.get("trim", {}))
        cur, pos = d.get("current"), float(d.get("pos") or 0)
        if isinstance(cur, dict) and d.get("status") in ("playing", "loading"): self.resume = (cur, pos)  # a restart (deploy) carries on where it was
        elif isinstance(cur, dict) and d.get("status") == "paused": self.current, self.status, self.pos_base = cur, "paused", pos
        elif isinstance(cur, dict): self.queue.insert(0, cur)

    def save(self):
        with self.lock:
            pub = lambda it: {k: v for k, v in it.items() if not k.startswith("_")}
            d = {"queue": [pub(q) for q in self.queue], "current": pub(self.current) if self.current else None, "master": self.master, "levels": self.levels, "on": self.on, "trim": self.trim,
                 "status": self.status, "pos": round(self.pos(), 1)}
        tmp = self.file() + ".tmp"
        try:
            with open(tmp, "w") as f: json.dump(d, f)
            os.replace(tmp, self.file())
        except OSError as e: log("state save failed", e)

    def pos(self):
        if self.status == "playing": return self.pos_base + (time.time() - self.started)
        return self.pos_base


S = State()
CMDS = queue.Queue()
HISTORY = 50


def advance():
    """The current song is done with (ended, skipped or replaced): it goes on the history list for "previous"."""
    with S.lock:
        if S.current:
            S.history.append({k: v for k, v in S.current.items() if not k.startswith("_")}); del S.history[:-HISTORY]
        S.current = None


def default_on(cid): return not str(cid).startswith("board-")  # a board page plays only when switched on; Macs and the Desk play unless switched off


def is_on(cid): return S.on.get(cid, default_on(cid))


def effective(cid):
    lvl = S.levels.get(cid, 50); on = is_on(cid)
    return max(0, min(100, round(lvl * S.master / 100))), not on


def push_volume(cid):
    pct, muted = effective(cid)
    rpc("Client.SetVolume", {"id": cid, "volume": {"percent": pct, "muted": muted}})


def push_trim(cid):
    """Sync trim: + ms = this device plays later. Snapcast's latency is the other way round (it plays that much earlier)."""
    rpc("Client.SetLatency", {"id": cid, "latency": -int(S.trim.get(cid, 0))})


def push_all():
    try: cl = clients_of(rpc("Server.GetStatus"))
    except Exception as e: return log("volume push skipped:", e)
    for c in cl:
        try: push_volume(c["id"])
        except Exception as e: log("volume", c["id"], e)


# ---- resolving URLs (metadata on add; the actual stream URL just before it plays, since YouTube's links expire)
YT_LOCK = threading.Lock()  # one yt-dlp at a time: its JS solver (deno) takes 200-300 MB and a whole core for a few seconds


def run_json(args, timeout):
    url = args[-1]
    with YT_LOCK: p = subprocess.run(YTDLP + (["--proxy", PROXY] if via_proxy(url) else []) + args, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        err = (p.stderr.strip().splitlines() or ["yt-dlp failed"])[-1][:300]
        if via_proxy(url) and ("Connection refused" in err or "Unable to connect to proxy" in err or "timed out" in err):
            err = "YouTube plays through the Mac mini, and it isn't reachable right now (asleep or off?)."
        raise RuntimeError(err)
    return json.loads(p.stdout)


def is_list(url):
    u = urlparse(url)
    return "list=" in u.query or u.path.rstrip("/").endswith(("/playlist", "/videos", "/sets")) or "/album/" in u.path


def item_of(d, url):
    """A full yt-dlp answer -> one queue item that already carries its stream link (so it starts without a second lookup)."""
    f = d["requested_formats"][0] if d.get("requested_formats") else d
    it = {"id": uuid.uuid4().hex[:10], "url": d.get("webpage_url") or url, "title": (d.get("title") or url)[:200], "duration": d.get("duration")}
    if f.get("url"): it["_src"] = [f["url"], f.get("http_headers") or {}, time.time()]
    return it


def plain_query(value):
    """A typed song name (not a URL): printable, bounded, no control characters."""
    return isinstance(value, str) and 1 <= len(value.strip()) <= 200 and not any(c in value for c in '\r\n\t')


def expand(url):
    """One URL -> queue items. A playlist becomes its entries (at most MAX_QUEUE); a single song is resolved fully right away."""
    hit = _resolved.get(url)
    if hit: return [dict(hit)]
    plain = not url.lower().startswith(('http://', 'https://'))
    # SoundCloud works straight from EC2 (no residential proxy or cookies), so
    # it is the default for song names. YouTube stays available for direct links
    # and as a fallback when SoundCloud has nothing.
    targets = ['scsearch1:' + url.strip(), 'ytsearch1:' + url.strip()] if plain else [url]
    d = None; last = None
    for target in targets:
        try:
            d = run_json(["--flat-playlist", "-J", target] if is_list(target) else ["-f", "bestaudio/best", "--no-playlist", "-J", target], 60)
            break
        except Exception as e:
            last = e
    if d is None:
        path = urlparse(url).path.lower()
        if via_proxy(url) or not (path.endswith(AUDIO_EXT) or "Unsupported URL" in str(last or "")): raise last
        log("not a page yt-dlp knows; playing it as a plain stream")
        return [{"id": uuid.uuid4().hex[:10], "url": url, "title": url.rsplit("/", 1)[-1][:120] or url, "duration": None}]
    items = []
    if d.get("_type") == "playlist" and d.get("entries"):
        for e in d["entries"][:MAX_QUEUE]:
            u = e.get("url") or e.get("webpage_url")
            if not u: continue
            if not u.startswith("http") and e.get("ie_key") == "Youtube": u = f"https://www.youtube.com/watch?v={u}"
            items.append({"id": uuid.uuid4().hex[:10], "url": u, "title": (e.get("title") or u)[:200], "duration": e.get("duration")})
    else:
        items.append(item_of(d, url))
    return items


def stream_of(item, fresh=False):
    src = item.get("_src")
    if src and not fresh and time.time() - src[2] < 3 * 3600: return src[0], src[1]  # YouTube links last about 6 h
    try:
        it = item_of(run_json(["-f", "bestaudio/best", "--no-playlist", "-J", item["url"]], 60), item["url"])
        if it.get("duration") and not item.get("duration"): item["duration"] = it["duration"]
        item["_src"] = it["_src"]
        return it["_src"][0], it["_src"][1]
    except Exception as e:
        if not via_proxy(item["url"]) and public_url(item["url"]): log("resolve failed, playing the URL directly:", e); return item["url"], {}
        raise


# ---- playback (one worker thread owns ffmpeg)
class Player:
    def __init__(self, fd):
        self.fd = fd; self.proc = None; self.src = None; self.fails = 0

    def kill(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try: p.wait(3)
            except subprocess.TimeoutExpired: p.kill(); p.wait()

    def start(self, pos=0.0, fresh=True):
        self.kill()
        with S.lock:
            if S.current is None:
                if not S.queue: S.status = "stopped"; S.pos_base = 0.0; return
                S.current = S.queue.pop(0)
            item = S.current; S.status = "loading"; S.error = ""
        S.save()
        try:
            if fresh or not self.src or time.time() - self.src[2] > 3600:
                url, hdrs = stream_of(item, fresh=self.fails > 1); self.src = (url, hdrs, time.time())
        except Exception as e:
            log("cannot play", item.get("url"), e)
            with S.lock: S.error = f"Could not play {item.get('title')}: {e}"[:300]; S.current = None
            self.src = None
            return self.start(0.0)
        url, hdrs, _ = self.src
        log("ffmpeg source", url[:140])
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
        if via_proxy(url): cmd += ["-http_proxy", PROXY]
        if hdrs: cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in hdrs.items() if "\n" not in f"{k}{v}")]
        if url.startswith("http"): cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_on_network_error", "1", "-reconnect_delay_max", "5"]
        if pos > 0.5: cmd += ["-ss", f"{pos:.2f}"]
        cmd += ["-i", url, "-vn", "-ac", "2", "-ar", "48000", "-f", "s16le", "pipe:1"]
        self.proc = subprocess.Popen(cmd, stdout=self.fd, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with S.lock: S.status = "playing"; S.pos_base = pos; S.started = time.time()
        log("playing", item.get("title"), f"from {pos:.0f}s" if pos else "")

    def pause(self):
        if S.status != "playing": return
        with S.lock: S.pos_base = S.pos(); S.status = "paused"
        self.kill()

    def stop(self):
        self.kill()
        with S.lock: S.status = "stopped"; S.pos_base = 0.0
        S.save()

    def prefetch(self):
        """While a song plays, look up the next song's stream link in the background so it follows without a gap."""
        with S.lock:
            nxt = S.queue[0] if S.queue and S.status == "playing" else None
            dur = (S.current or {}).get("duration") or 0; pos = S.pos()
        if not nxt or nxt.get("_src") or nxt.get("_fetching") or time.time() - nxt.get("_failed", 0) < 300: return
        if time.time() - S.started < 1: return  # let the current song start first, then cache the next link so Next/auto-advance is instant
        nxt["_fetching"] = True
        def go():
            try: stream_of(nxt)
            except Exception as e: log("prefetch", e); nxt["_failed"] = time.time()
            finally: nxt.pop("_fetching", None)
        threading.Thread(target=go, daemon=True).start()

    def tick(self):
        self.prefetch()
        p = self.proc
        if not p or p.poll() is None or S.status != "playing": return
        rc = p.returncode; err = (p.stderr.read() or b"").decode(errors="replace").strip()[-300:] if p.stderr else ""
        self.proc = None
        dur = (S.current or {}).get("duration") or 0
        if (rc == 0 and not dur) or (dur and S.pos() >= dur - 8):  # the song ended (a clean exit well before the end is a dropped link)
            self.fails = 0
            advance()
            return self.start(0.0)
        if time.time() - S.started > 60: self.fails = 0  # it played a good while since the last drop: a fresh count
        self.fails += 1
        log("ffmpeg stopped", rc, f"at {S.pos():.0f}/{dur}s", err)
        if self.fails == 1: return self.start(S.pos(), fresh=False)  # a dropped link: the same link again first (about 1 s)
        if self.fails <= 3: return self.start(S.pos(), fresh=True)  # then a fresh link from YouTube
        self.fails = 0
        with S.lock: S.error = f"Stream failed: {err}"[:300]; S.current = None
        self.start(0.0)


def worker(pl):
    last_save = 0
    if S.resume:
        cur, pos = S.resume; S.resume = None
        with S.lock: S.current = cur
        log("resuming", cur.get("title"), f"at {pos:.0f}s")
        try: pl.start(pos, fresh=True)
        except Exception as e: log("resume failed:", e)
    while True:
        if S.status == "playing" and time.time() - last_save > 10: S.save(); last_save = time.time()  # so a restart knows the position
        try: op, arg = CMDS.get(timeout=0.02)
        except queue.Empty: op = None
        try:
            if op == "play":  # start/continue: resume a paused song, or start the queue
                if S.status == "paused": pl.start(S.pos_base, fresh=False)
                elif S.status in ("stopped",) or not pl.proc: pl.start(0.0)
            elif op == "playnow":
                pl.kill(); advance(); pl.start(0.0)
            elif op == "prev":  # past the first 5 s: back to the start of this song; otherwise the song before it
                if S.current and (S.pos() > 5 or not S.history): pl.start(0.0, fresh=False)
                elif S.history:
                    pl.kill()
                    with S.lock:
                        if S.current: S.queue.insert(0, S.current)
                        S.current = S.history.pop()
                    pl.start(0.0)
            elif op == "pause": pl.pause()
            elif op == "next":
                pl.kill(); advance(); pl.start(0.0)
            elif op == "stop": pl.stop()
            elif op == "seek" and S.current: pl.start(float(arg), fresh=False)
            pl.tick()
        except Exception as e:
            log("worker:", repr(e))


# ---- control API (loopback, bearer token)
def token():
    try: return open(os.path.join(DATA, "token")).read().strip()
    except OSError: return ""


def public(it): return {k: v for k, v in it.items() if not k.startswith("_")}


def snapshot():
    with S.lock:
        cur = dict(public(S.current), pos=round(S.pos(), 1)) if S.current else None
        st = {"status": S.status, "current": cur, "queue": [public(q) for q in S.queue], "master": S.master, "levels": dict(S.levels), "on": dict(S.on), "trim": dict(S.trim), "error": S.error, "has_prev": bool(S.history) or bool(S.current)}
    try:
        status = rpc("Server.GetStatus", timeout=2)
        cl = clients_of(status)
        streams = [{"id": s.get("id"), "status": s.get("status")} for s in status.get("server", {}).get("streams", [])]
        st["server"] = {"ok": True, "version": (status.get("server", {}).get("server", {}).get("snapserver") or {}).get("version"), "streams": streams}
    except Exception as e:
        cl = []; st["server"] = {"ok": False, "error": str(e)[:200]}
    for c in cl:
        c["level"] = S.levels.get(c["id"], 50); c["on"] = is_on(c["id"]); c["trim"] = S.trim.get(c["id"], 0)
    st["clients"] = cl
    return st


def search_rows(q, limit=8):
    """Search SoundCloud first (EC2-friendly), then YouTube as a fallback."""
    last = None
    for prefix in ("scsearch", "ytsearch"):
        try:
            with YT_LOCK:
                p = subprocess.run(SEARCH_YTDLP + ['--flat-playlist', '-J', f'{prefix}{limit}:{q}'], capture_output=True, text=True, timeout=60)
            if p.returncode != 0:
                raise RuntimeError((p.stderr.strip().splitlines() or ['search failed'])[-1][:200])
            d = json.loads(p.stdout)
            rows = []
            for e in (d.get("entries") or [])[:limit]:
                u = e.get("url") or e.get("webpage_url")
                if not u: continue
                if not u.startswith('http') and e.get("ie_key") == "Youtube":
                    u = 'https://www.youtube.com/watch?v=' + u
                rows.append({"id": uuid.uuid4().hex[:10], "url": u,
                             "title": (e.get("title") or u)[:200], "duration": e.get("duration")})
            if rows:
                log("search via", prefix, len(rows), "results")
                return rows
        except Exception as e:
            last = e
    raise last or RuntimeError("no search results")


def apply(req):
    op = req.get("op")
    if op == "search":
        q = str(req.get("q") or '').strip()[:200]
        if not q: return 400, {"error": "Type a song name."}
        cached = _search_cache.get(q.lower())
        if cached and time.time() - cached[0] < 300:
            return 200, {"results": cached[1]}
        try:
            rows = search_rows(q)
        except Exception as e:
            return 502, {"error": f"Search failed: {str(e)[:200]}"}
        _search_cache[q.lower()] = (time.time(), rows)
        def warm_rows():
            for item in rows:
                try:
                    stream_of(item)
                    _resolved[item["url"]] = item
                except Exception as e:
                    log("warm search", item.get("title"), e)
        threading.Thread(target=warm_rows, daemon=True).start()
        return 200, {"results": rows}
    if op == "add":
        url = req.get("url")
        if not public_url(url) and not plain_query(url): return 400, {"error": "Paste a public link or type a song name."}
        try: items = expand(url)
        except Exception as e: return 422, {"error": f"Couldn't open that link: {e}"[:300]}
        if not items: return 422, {"error": "That playlist is empty."}
        with S.lock:
            room = MAX_QUEUE - len(S.queue)
            if room <= 0: return 409, {"error": "The queue is full."}
            items = items[:room]
            if req.get("now"): S.queue[0:0] = items
            else: S.queue.extend(items)
        S.save()

        def warm_first():
            try:
                with S.lock:
                    first = S.queue[0] if S.queue else None
                if first and not first.get("_src"):
                    stream_of(first)
                    S.save()
            except Exception as e:
                log("warm first", e)

        threading.Thread(target=warm_first, daemon=True).start()
        if req.get("now"): CMDS.put(("playnow", None))
        elif S.status == "stopped": CMDS.put(("play", None))
        return 200, {"ok": True, "added": len(items), "title": items[0]["title"] if items else ""}
    if op == "jump":  # play this queued song now
        with S.lock:
            ids = [q["id"] for q in S.queue]
            if req.get("id") not in ids: return 404, {"error": "That song isn't in the queue any more."}
            S.queue.insert(0, S.queue.pop(ids.index(req["id"])))
        CMDS.put(("playnow", None)); return 200, {"ok": True}
    if op in ("play", "pause", "next", "stop", "prev"):
        CMDS.put((op, None)); return 200, {"ok": True}
    if op == "seek":
        try: CMDS.put(("seek", max(0.0, float(req.get("pos")))))
        except (TypeError, ValueError): return 400, {"error": "bad position"}
        return 200, {"ok": True}
    if op == "remove":
        with S.lock: S.queue = [q for q in S.queue if q.get("id") != req.get("id")]
        S.save(); return 200, {"ok": True}
    if op == "clear":
        with S.lock: S.queue = []
        S.save(); return 200, {"ok": True}
    if op == "move":  # move one queue item to a new index
        with S.lock:
            ids = [q["id"] for q in S.queue]
            if req.get("id") not in ids: return 404, {"error": "not in the queue"}
            it = S.queue.pop(ids.index(req["id"]))
            S.queue.insert(max(0, min(len(S.queue), int(req.get("to", 0)))), it)
        S.save(); return 200, {"ok": True}
    if op == "master":
        try: S.master = max(0, min(100, int(req.get("value"))))
        except (TypeError, ValueError): return 400, {"error": "bad volume"}
        S.save(); push_all(); return 200, {"ok": True}
    if op in ("level", "on"):
        cid = req.get("id")
        if not isinstance(cid, str) or not 0 < len(cid) <= 128: return 400, {"error": "bad device"}
        try:
            if op == "level": S.levels[cid] = max(0, min(100, int(req.get("value"))))
            else: S.on[cid] = bool(req.get("value"))
        except (TypeError, ValueError): return 400, {"error": "bad value"}
        S.save()
        try: push_volume(cid)
        except Exception as e:
            if "Client not found" in str(e): return 200, {"ok": True, "pending": True}  # saved; applied when that device joins
            return 502, {"error": f"snapserver: {e}"[:200]}
        return 200, {"ok": True}
    if op == "trim":
        cid = req.get("id")
        if not isinstance(cid, str) or not 0 < len(cid) <= 128: return 400, {"error": "bad device"}
        try: S.trim[cid] = max(-300, min(300, int(req.get("value"))))
        except (TypeError, ValueError): return 400, {"error": "bad value"}
        S.save()
        try: push_trim(cid)
        except Exception as e:
            if "Client not found" in str(e): return 200, {"ok": True, "pending": True}
            return 502, {"error": f"snapserver: {e}"[:200]}
        return 200, {"ok": True}
    if op == "name":
        cid, name = req.get("id"), str(req.get("value") or "").strip()[:40]
        if not isinstance(cid, str) or not name: return 400, {"error": "bad name"}
        try: rpc("Client.SetName", {"id": cid, "name": name})
        except Exception as e: return 502, {"error": f"snapserver: {e}"[:200]}
        return 200, {"ok": True}
    return 400, {"error": "unknown op"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def authed(self):
        t = token(); h = self.headers.get("Authorization") or ""
        return bool(t) and hmac.compare_digest(h.encode(), f"Bearer {t}".encode())

    def do_GET(self):
        if self.path == "/healthz": return self.reply(200, {"ok": True})
        if not self.authed(): return self.reply(401, {"error": "token"})
        if self.path == "/state": return self.reply(200, snapshot())
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if not self.authed(): return self.reply(401, {"error": "token"})
        if self.path != "/cmd": return self.reply(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 4096: return self.reply(413, {"error": "size"})
            req = json.loads(self.rfile.read(n))
            if not isinstance(req, dict): raise ValueError
        except ValueError: return self.reply(400, {"error": "bad json"})
        try: code, out = apply(req)
        except Exception as e: code, out = 500, {"error": str(e)[:200]}
        self.reply(code, out)


def watch_clients():
    """New clients get their stored level (or 50 x master) as soon as they join; names for the Macs."""
    seen = set()
    while True:
        time.sleep(3)
        try: cl = clients_of(rpc("Server.GetStatus"))
        except Exception: continue
        for c in cl:
            if c["connected"] and c["id"] not in seen:
                seen.add(c["id"])
                try:
                    push_volume(c["id"])
                    if S.trim.get(c["id"]) or c.get("latency"): push_trim(c["id"])
                    if c["id"] in NAMES and c["name"] != NAMES[c["id"]]: rpc("Client.SetName", {"id": c["id"], "name": NAMES[c["id"]]})
                except Exception as e: log("join setup", c["id"], e)
            elif not c["connected"]: seen.discard(c["id"])


def main():
    os.makedirs(os.path.join(DATA, "snap"), exist_ok=True)
    snap = None
    if SNAPSERVER != "none":
        snap = subprocess.Popen([SNAPSERVER, "-c", os.environ.get("SNAP_CONF", "/etc/snapserver.conf")])
        for _ in range(50):
            if os.path.exists(FIFO): break
            time.sleep(0.1)
    if not os.path.exists(FIFO): os.mkfifo(FIFO, 0o600)
    fd = os.open(FIFO, os.O_RDWR)  # held open for good: snapserver never sees the pipe close between songs
    pl = Player(fd)
    threading.Thread(target=worker, args=(pl,), daemon=True).start()
    threading.Thread(target=watch_clients, daemon=True).start()
    srv = ThreadingHTTPServer(API, H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log("music player on", API, "snapserver pid", snap.pid if snap else "-")

    def bye(*_):
        pl.kill()
        if snap: snap.terminate()
        os._exit(0)
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGINT, bye)
    while True:
        time.sleep(2)
        if snap and snap.poll() is not None: log("snapserver exited", snap.returncode); pl.kill(); os._exit(1)  # the container restarts both


if __name__ == "__main__": main()
