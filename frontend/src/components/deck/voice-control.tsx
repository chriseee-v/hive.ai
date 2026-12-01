import { useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { Mic, Send, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspace } from "@/components/deck/workspace-provider";
import type { Tab } from "@/components/deck/hive-provider";
import { cn } from "@/lib/utils";

const API = `${window.location.protocol}//${window.location.hostname}:${(import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] as string) || "8001"}`;

type Reply = {
  transcript: string;
  intent: string;
  response: string;
  action?: { type: string; tab?: string; tool?: string } | null;
  knowledge?: string[];
  suggestions?: string[];
};

/** Global voice control: browser speech -> deck MCP tools, no API key needed. */
export function VoiceControl({ active }: { active: Tab | "Today" }) {
  const navigate = useNavigate();
  const workspace = useWorkspace();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [reply, setReply] = useState<Reply | null>(null);
  const [error, setError] = useState("");

  async function send(value: string) {
    const command = value.trim();
    if (!command || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API}/api/voice/command`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: command,
          context: {
            tab: active,
            musicTarget: window.localStorage.getItem("hivedeck.musicTarget") || "",
          },
        }),
      });
      const data = (await response.json()) as Reply;
      if (!response.ok) throw new Error((data as unknown as { detail?: string }).detail || "Voice command failed");
      setReply(data);
      setText("");
      if (data.action?.type === "navigate" && data.action.tab) {
        const tab = data.action.tab as Tab;
        workspace.dispatch({ type: "open", tab, current: active === "Today" ? "Hardware" : active, split: false });
        void navigate({ to: "/", search: { tab } });
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Voice command failed");
    } finally {
      setBusy(false);
    }
  }

  function listen() {
    const Speech = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Speech) {
      setError("Voice input needs Chrome or Edge. You can type a command instead.");
      return;
    }
    const recognition = new Speech();
    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.onstart = () => setListening(true);
    recognition.onend = () => setListening(false);
    recognition.onerror = () => setListening(false);
    recognition.onresult = (event: any) => {
      const transcript = String(event.results[0][0].transcript || "");
      setText(transcript);
      void send(transcript);
    };
    recognition.start();
  }

  return <>
    <button type="button" onClick={() => setOpen((value) => !value)} title="Voice control"
      aria-label="Voice control" aria-expanded={open}
      className={cn("fixed bottom-5 right-5 z-40 grid h-12 w-12 place-items-center rounded-full border shadow-lg transition-colors",
        listening ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-foreground hover:border-primary hover:text-primary")}>
      <Mic size={18} />
    </button>
    {open && <div className="fixed bottom-20 right-5 z-40 w-[min(92vw,390px)] rounded-lg border border-border bg-background/95 p-4 shadow-2xl backdrop-blur">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-muted-foreground">Hivedeck voice</p>
          <p className="text-sm font-semibold">Control the deck by voice</p>
        </div>
        <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Close voice control" onClick={() => setOpen(false)}><X /></Button>
      </div>
      <div className="min-h-[64px] rounded-md border border-border bg-card p-3 text-[13px] leading-5">
        {busy ? <span className="text-muted-foreground">Working…</span>
          : reply ? <>
            <p className="font-mono text-[10px] uppercase text-muted-foreground">{reply.transcript || "Command"}</p>
            <p className="mt-1 whitespace-pre-wrap">{reply.response}</p>
            {reply.action?.tool && <p className="mt-2 font-mono text-[10px] text-muted-foreground">tool: {reply.action.tool}</p>}
            {reply.knowledge && reply.knowledge.length > 1 && <ul className="mt-2 list-disc pl-4 text-xs text-muted-foreground">{reply.knowledge.slice(1).map((line) => <li key={line}>{line}</li>)}</ul>}
          </>
          : <p className="text-muted-foreground">Tap the mic and say something like “what's playing” or “open Music”.</p>}
      </div>
      {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {(reply?.suggestions ?? ["what's playing", "lights on", "open Music"]).slice(0, 5).map((suggestion) => (
          <button key={suggestion} type="button" disabled={busy} onClick={() => void send(suggestion)}
            className="rounded-full border border-border px-2.5 py-1 text-[10px] text-muted-foreground hover:border-primary hover:text-foreground disabled:opacity-50">{suggestion}</button>
        ))}
      </div>
      <form className="mt-3 flex items-center gap-2" onSubmit={(event) => { event.preventDefault(); void send(text); }}>
        <input aria-label="Voice command" value={text} onChange={(event) => setText(event.target.value)} placeholder="Type a command…"
          className="h-10 min-w-0 flex-1 rounded-md border border-border bg-card px-3 text-sm outline-none placeholder:text-muted-foreground focus:border-primary" />
        <Button type="button" variant="outline" size="icon" className="h-10 w-10 shrink-0" title="Push to talk" aria-label="Push to talk" onClick={listen} disabled={busy || listening}><Mic size={16} /></Button>
        <Button type="submit" size="icon" className="h-10 w-10 shrink-0" aria-label="Send command" disabled={busy || !text.trim()}><Send size={16} /></Button>
      </form>
    </div>}
  </>;
}
