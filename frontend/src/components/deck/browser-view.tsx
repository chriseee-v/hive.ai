import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Globe, RefreshCw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { commandCentreApi } from "@/lib/command-centre-api";
import { desktopOllamaStatus, isDesktopCompanion, type DesktopOllamaStatus } from "@/lib/desktop";

const API = commandCentreApi();
type Session = { id: string; url: string; title: string; active: boolean };

async function j(method: string, path: string, body?: any) {
  const res = await fetch(`${API}${path}`, {
    method,
    credentials: "include",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as any)?.detail || (data as any)?.error || `Request failed (${res.status})`);
  return data;
}

export function BrowserView() {
  const [session, setSession] = useState<Session | null>(null);
  const [initialUrl] = useState(() => (typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("browser_url") || "" : ""));
  const [url, setUrl] = useState(initialUrl || "https://example.com");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [pwState, setPwState] = useState("");
  const startedRef = useRef(false);
  const [shot, setShot] = useState("");
  const imgRef = useRef<HTMLImageElement | null>(null);
  const timerRef = useRef<number | null>(null);
  const refreshingRef = useRef(false);
  const sessionRef = useRef<Session | null>(null);
  useEffect(() => { sessionRef.current = session; }, [session]);

  // Desktop companion (Electron shell): bridge is present only there.
  const [companion, setCompanion] = useState(false);
  const [companionOllama, setCompanionOllama] = useState<DesktopOllamaStatus | null>(null);
  useEffect(() => {
    if (!isDesktopCompanion()) return;
    setCompanion(true);
    void desktopOllamaStatus().then((s) => { if (s) setCompanionOllama(s); });
  }, []);

  const refresh = async (sid?: string) => {
    const id = sid || sessionRef.current?.id;
    if (!id || refreshingRef.current) return;
    refreshingRef.current = true;
    try {
      const data = await j("GET", `/api/browser/session/${id}/screenshot?quality=55`);
      setShot(`data:${data.mime};base64,${data.base64}`);
      setSession((s) => (s ? { ...s, url: data.url, title: data.title } : { id, url: data.url, title: data.title, active: true }));
      setUrl((prev) => (document.activeElement?.getAttribute("aria-label") === "Browser URL" ? prev : (data.url || prev)));
    } finally {
      refreshingRef.current = false;
    }
  };

  useEffect(() => { j("GET", "/api/browser/status").then((d) => { if (d?.playwright) setPwState(String(d.playwright)); if (d?.session) { setSession(d.session); setUrl((prev) => (prev === "https://example.com" && initialUrl ? prev : (d.session.url || prev))); void refresh(d.session.id); } }).catch(() => {}); }, []);

  // Auto-open a preview URL handed over from Swarm (?browser_url=...), and
  // poll Playwright setup state while the agent installs it on the PC.
  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    const tick = async () => {
      if (!alive) return;
      try {
        const d = await j("GET", "/api/browser/status");
        if (!alive) return;
        const pw = d?.playwright ? String(d.playwright) : "";
        if (pw) setPwState(pw);
        if (initialUrl && !startedRef.current && (pw === "" || pw === "ok")) {
          startedRef.current = true;
          try { await startWithRef.current(initialUrl); } catch (e: any) { startedRef.current = false; setError(e?.message || "Could not open preview"); }
          return;
        }
        if (!initialUrl && pw !== "missing" && pw !== "installing") return;
      } catch { /* keep polling below */ }
      if (alive) timer = window.setTimeout(tick, 3000);
    };
    timer = window.setTimeout(tick, initialUrl ? 300 : 3000);
    return () => { alive = false; if (timer) window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!session?.id) return;
    let alive = true;
    const tick = async () => {
      if (!alive || !sessionRef.current?.id) return;
      try { await refresh(sessionRef.current.id); } catch {}
      if (alive) timerRef.current = window.setTimeout(tick, 800);
    };
    timerRef.current = window.setTimeout(tick, 800);
    return () => { alive = false; if (timerRef.current) window.clearTimeout(timerRef.current); };
  }, [session?.id]);

  const run = async (fn: () => Promise<void>) => { setBusy(true); setError(""); try { await fn(); } catch (e: any) { setError(e?.message || "Browser action failed"); } finally { setBusy(false); } };
  const fire = async (fn: () => Promise<void>) => { try { await fn(); } catch (e: any) { setError(e?.message || "Browser action failed"); } };

  const startWith = async (target: string) => {
    if (!sessionRef.current) {
      const s = await j("POST", "/api/browser/session/start", { url: target });
      setSession(s);
      sessionRef.current = s;
      await refresh(s.id);
      return;
    }
    const s = await j("POST", `/api/browser/session/${sessionRef.current.id}/navigate`, { url: target });
    setSession(s);
    await refresh(sessionRef.current.id);
  };
  const startWithRef = useRef(startWith);
  startWithRef.current = startWith;

  const startOrGo = () => run(async () => { await startWith(url); });

  const close = () => run(async () => { if (!session) return; await j("POST", `/api/browser/session/${session.id}/close`); setSession(null); setShot(""); });
  const nav = (dir: "back" | "forward" | "reload") => run(async () => { if (!session) return; const s = await j("POST", `/api/browser/session/${session.id}/${dir}`); setSession(s); await refresh(session.id); });

  const toViewport = (e: React.MouseEvent<HTMLImageElement>) => {
    const rect = imgRef.current!.getBoundingClientRect();
    return { x: ((e.clientX - rect.left) / rect.width) * 1280, y: ((e.clientY - rect.top) / rect.height) * 800 };
  };

  const onClick = async (e: React.MouseEvent<HTMLImageElement>) => {
    if (!session || !imgRef.current) return;
    const { x, y } = toViewport(e);
    void fire(async () => { await j("POST", `/api/browser/session/${session.id}/click`, { x, y }); await refresh(session.id); });
  };

  const onWheel = async (e: React.WheelEvent<HTMLDivElement>) => {
    if (!session) return;
    e.preventDefault();
    void fire(async () => { await j("POST", `/api/browser/session/${session.id}/scroll`, { deltaX: e.deltaX, deltaY: e.deltaY }); });
  };

  const onKeyDown = async (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (!session) return;
    const key = e.key;
    const map: Record<string, string> = { Enter: "Enter", Backspace: "Backspace", Tab: "Tab", Escape: "Escape", ArrowLeft: "ArrowLeft", ArrowRight: "ArrowRight", ArrowUp: "ArrowUp", ArrowDown: "ArrowDown", Delete: "Delete" };
    if (map[key]) {
      e.preventDefault();
      void fire(async () => { await j("POST", `/api/browser/session/${session.id}/press`, { key: map[key] }); await refresh(session.id); });
      return;
    }
    if (key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      void fire(async () => { await j("POST", `/api/browser/session/${session.id}/type`, { text: key }); });
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col gap-3 overflow-hidden">
      <div className="border border-border bg-card p-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="mr-2 flex items-center gap-2">
            <Globe size={16} className="text-muted-foreground" />
            <div>
              <div className="font-mono text-[10px] tracking-widest text-muted-foreground">IN-APP BROWSER (LOCAL PC EXECUTION)</div>
              <div className="text-xs text-muted-foreground truncate max-w-[420px]">{session ? (session.title || session.url) : "No active session"}</div>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={() => nav("back")} disabled={!session || busy}><ArrowLeft size={14} /></Button>
          <Button variant="outline" size="sm" onClick={() => nav("forward")} disabled={!session || busy}><ArrowRight size={14} /></Button>
          <Button variant="outline" size="sm" onClick={() => nav("reload")} disabled={!session || busy}><RefreshCw size={14} /></Button>
          <input aria-label="Browser URL" value={url} onChange={(e) => setUrl(e.target.value)} onKeyDown={(e)=>{ if(e.key==="Enter") void startOrGo(); }} className="h-9 min-w-[240px] flex-1 rounded-md border border-border bg-background px-3 text-sm outline-none focus:border-primary" placeholder="https://..." />
          <Button size="sm" onClick={startOrGo} disabled={busy || !url.trim()}>{session ? "Go" : "Start"}</Button>
          {session && <Button variant="outline" size="sm" onClick={close} disabled={busy}><X size={14} />Close</Button>}
          <div className="font-mono text-[10px] text-muted-foreground">Click, scroll, type directly in the page</div>
          {companion && (
            <span className="rounded-sm border border-primary/40 px-2 py-1 font-mono text-[10px] text-primary" title="Running inside the Hivedeck desktop companion: the native browser pane is the shell's right pane; local agents can drive it via the loopback bridge (~/.hivedeck/desktop-bridge.json)">
              Desktop companion{companionOllama ? (companionOllama.running ? ` · Ollama ${companionOllama.models.length} models` : " · Ollama not running") : ""}
            </span>
          )}
        </div>
        {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
        {(pwState === "installing" || pwState === "missing") && (
          <p className="mt-2 text-xs text-muted-foreground">Installing Playwright + Chromium on your PC (one-time automatic setup) — the Browser will be ready here in a few minutes…</p>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-auto border border-border bg-background p-2 outline-none" tabIndex={0} onKeyDown={onKeyDown} onWheel={onWheel}>
        {shot ? (
          <img ref={imgRef} src={shot} alt="Browser preview" onClick={onClick} className="h-auto w-full cursor-pointer rounded-sm border border-border select-none" draggable={false} />
        ) : (
          <div className="grid min-h-[320px] place-items-center text-center text-sm text-muted-foreground">
            <div><Globe className="mx-auto mb-3 h-8 w-8" /><p>Start a browser session to use it here.</p><p className="mt-1 text-xs">Runs on your connected local PC through Hivedeck (no relay).</p></div>
          </div>
        )}
      </div>
    </div>
  );
}
