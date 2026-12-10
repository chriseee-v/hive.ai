import { useEffect, useRef, useState } from "react";
import { Mascot } from "@/components/ui/mascot";
import { getAgent } from "@/lib/mascot-agents";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

type Line =
  | { id: string; kind: "user"; text: string }
  | { id: string; kind: "agent"; agent: string; name: string; role: string; text: string }
  | { id: string; kind: "system"; text: string };

let seq = 0;
const nextId = () => `l${++seq}`;

async function saveExchange(prompt: string, turns: { agent: string; name: string; role: string; text: string }[]) {
  const init: RequestInit = { method: "GET", credentials: "include" };
  let existing: { role: string; text: string }[] = [];
  try {
    const res = await fetch(`${API}/api/playground/conversations?agent_id=Roundtable`, init);
    if (res.ok) {
      const data = await res.json();
      if (data?.origin === "hivedeck" && Array.isArray(data?.messages)) existing = data.messages;
    }
  } catch { /* start fresh */ }
  const added = [
    { role: "user", text: prompt },
    ...turns.map((t) => ({ role: "assistant", text: `${t.name} (${t.role}): ${t.text}` })),
  ].map((m) => ({ ...m, text: m.text.slice(0, 12000) }));
  await fetch(`${API}/api/playground/conversations`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agent_id: "Roundtable", messages: [...existing, ...added].slice(-500) }),
  });
}

/** Terminal-style roundtable: ask something and watch the crew converse. */
export function SwarmTerminal({ onSaved }: { onSaved?: () => void }) {
  const [lines, setLines] = useState<Line[]>([]);
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [lines]);

  function typeLine(turn: { agent: string; name: string; role: string; text: string }) {
    return new Promise<void>((resolve) => {
      const id = nextId();
      setLines((l) => [...l, { id, kind: "agent", agent: turn.agent, name: turn.name, role: turn.role, text: "" }]);
      let i = 0;
      const step = () => {
        if (!alive.current) return resolve();
        i = Math.min(turn.text.length, i + 3);
        const shown = turn.text.slice(0, i);
        setLines((l) => l.map((x) => (x.id === id && x.kind === "agent" ? { ...x, text: shown } : x)));
        if (i < turn.text.length) window.setTimeout(step, 10);
        else resolve();
      };
      window.setTimeout(step, 120);
    });
  }

  async function run(raw: string) {
    const prompt = raw.trim();
    if (!prompt || running) return;
    setInput("");
    setRunning(true);
    setLines((l) => [...l, { id: nextId(), kind: "user", text: prompt }]);
    try {
      const r = await fetch(`${API}/api/swarm/roundtable`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(typeof d?.detail === "string" ? d.detail : `Roundtable failed (${r.status})`);
      const turns = (Array.isArray(d?.turns) ? d.turns : []) as { agent: string; name: string; role: string; text: string }[];
      for (const turn of turns) {
        await typeLine(turn);
      }
      try {
        await saveExchange(prompt, turns);
        onSaved?.();
      } catch { /* the terminal still shows the exchange */ }
    } catch (reason) {
      setLines((l) => [...l, { id: nextId(), kind: "system", text: reason instanceof Error ? reason.message : "Roundtable failed." }]);
    } finally {
      if (alive.current) setRunning(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-black font-mono text-[12px] text-neutral-300">
      <div className="flex items-center gap-2 border-b border-neutral-800 px-4 py-2 text-[10px] uppercase tracking-[0.25em] text-neutral-500">
        <span className="h-2 w-2 rounded-full bg-emerald-500/80" />
        swarm terminal
        <span className="ml-auto normal-case tracking-normal text-neutral-600">ask anything - the crew will answer</span>
      </div>
      <div ref={scroller} className="min-h-0 flex-1 space-y-2 overflow-y-auto px-4 py-3">
        {lines.length === 0 && (
          <div className="space-y-2 text-neutral-500">
            <p>Hivedeck swarm terminal. Type a request and press Enter.</p>
            <p>Octo plans, Scout researches, Quill writes - you see each turn.</p>
            <div className="flex items-center gap-3 pt-2 opacity-70">
              {["octo", "scout", "quill"].map((id) => (
                <span key={id} className="flex items-center gap-1.5">
                  <Mascot agentId={id} size={22} />
                  <span>{getAgent(id).name}</span>
                </span>
              ))}
            </div>
          </div>
        )}
        {lines.map((line) => {
          if (line.kind === "user") {
            return (
              <div key={line.id} className="flex gap-2">
                <span className="shrink-0 text-emerald-400">you@hivedeck:~$</span>
                <span className="whitespace-pre-wrap text-neutral-100">{line.text}</span>
              </div>
            );
          }
          if (line.kind === "system") {
            return (
              <div key={line.id} className="flex gap-2 text-red-400">
                <span className="shrink-0">!</span>
                <span className="whitespace-pre-wrap">{line.text}</span>
              </div>
            );
          }
          const meta = getAgent(line.agent);
          return (
            <div key={line.id} className="flex gap-2">
              <span className="mt-0.5 shrink-0"><Mascot agentId={line.agent} size={20} /></span>
              <div className="min-w-0">
                <div className="flex items-baseline gap-2">
                  <span className="font-semibold" style={{ color: meta.color }}>{line.name}</span>
                  <span className="text-[10px] uppercase tracking-widest text-neutral-600">{line.role}</span>
                </div>
                <p className="whitespace-pre-wrap leading-5 text-neutral-300">
                  {line.text}
                  <span className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-neutral-500 align-middle" />
                </p>
              </div>
            </div>
          );
        })}
      </div>
      <form
        className="flex items-center gap-2 border-t border-neutral-800 px-4 py-3"
        onSubmit={(event) => { event.preventDefault(); void run(input); }}
      >
        <span className="shrink-0 text-emerald-400">$</span>
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder={running ? "crew is working..." : "ask the swarm..."}
          disabled={running}
          aria-label="Swarm terminal input"
          className="min-w-0 flex-1 bg-transparent text-neutral-100 outline-none placeholder:text-neutral-600 disabled:opacity-60"
          autoComplete="off"
          spellCheck={false}
        />
        <button
          type="submit"
          disabled={running || !input.trim()}
          className="border border-neutral-700 px-3 py-1 text-[10px] uppercase tracking-widest text-neutral-400 hover:border-neutral-500 hover:text-neutral-200 disabled:opacity-40"
        >
          {running ? "..." : "run"}
        </button>
      </form>
    </div>
  );
}
