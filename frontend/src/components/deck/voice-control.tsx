import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "@tanstack/react-router";
import { VoiceBeam } from "voice-glow";
import { ThinkingOrb } from "thinking-orbs";
import { BigThinkingOrb } from "@/components/ui/big-thinking-orb";
import { useWorkspace } from "@/components/deck/workspace-provider";
import type { Tab } from "@/components/deck/hive-provider";
import { commandCentreApi } from "@/lib/command-centre-api";
import { cn } from "@/lib/utils";

const API = commandCentreApi();

type Reply = {
  transcript: string;
  intent: string;
  response: string;
  action?: { type: string; tab?: string; tool?: string } | null;
  options?: string[];
};

/** Voice control: live browser STT -> Hivedeck brain + MCP tools. */
export function VoiceControl({ active }: { active: Tab | "Today" }) {
  const navigate = useNavigate();
  const workspace = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [caption, setCaption] = useState("");
  const [options, setOptions] = useState<string[]>([]);
  const [micStream, setMicStream] = useState<MediaStream | null>(null);
  const [orbOpen, setOrbOpen] = useState(false);
  const [orbRun, setOrbRun] = useState(0);
  const [zoomed, setZoomed] = useState(false);
  const [pos, setPos] = useState<{x:number;y:number}>(() => {
    if (typeof window === "undefined") return { x: 20, y: 20 };
    try { const raw = localStorage.getItem("hivedeck.voiceBtnPos"); if (raw) return JSON.parse(raw); } catch {}
    return { x: window.innerWidth - 92, y: window.innerHeight - 92 };
  });
  const dragRef = useRef<{dx:number;dy:number;dragging:boolean;moved:boolean} | null>(null);
  const recognitionRef = useRef<any>(null);
  const captionTimer = useRef<number | null>(null);
  const silenceTimer = useRef<number | null>(null);
  const busyAbort = useRef<AbortController | null>(null);
  const speakAbort = useRef<AbortController | null>(null);
  const speakGen = useRef(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const lastHeardRef = useRef("");

  const showCaption = (text: string, ms = 5000) => {
    setCaption(text);
    if (captionTimer.current) window.clearTimeout(captionTimer.current);
    if (ms > 0) captionTimer.current = window.setTimeout(() => setCaption(""), ms);
  };

  const clearSilence = () => { if (silenceTimer.current) { window.clearTimeout(silenceTimer.current); silenceTimer.current = null; } };
  const armSilence = (fn: () => void, ms = 1000) => { clearSilence(); silenceTimer.current = window.setTimeout(fn, ms); };

  const stopMic = () => {
    setMicStream((s) => { s?.getTracks().forEach((t) => t.stop()); return null; });
  };

  const openOrb = () => { setOrbOpen(true); setOrbRun((n) => n + 1); };
  const closeOrb = () => { setOrbOpen(false); };

  useEffect(() => {
    if (!orbOpen) { setZoomed(false); return; }
    setZoomed(false);
    const raf = requestAnimationFrame(() => setZoomed(true));
    return () => cancelAnimationFrame(raf);
  }, [orbOpen, orbRun]);

  useEffect(() => {
    if (!orbOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, [orbOpen]);

  useEffect(() => {
    if (!orbOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      try { recognitionRef.current?.abort?.(); } catch {}
      try { if (recognitionRef.current instanceof MediaRecorder) recognitionRef.current.stop(); } catch {}
      recognitionRef.current = null;
      setListening(false);
      stopMic();
      stopSpeaking();
      closeOrb();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [orbOpen]);

  useEffect(() => () => {
    clearSilence();
    if (captionTimer.current) window.clearTimeout(captionTimer.current);
    try { recognitionRef.current?.abort?.(); } catch {}
    try { recognitionRef.current?.stop?.(); } catch {}
    busyAbort.current?.abort();
    stopSpeaking();
  }, []);

  function speechChunks(text: string): string[] {
    const clean = text.replace(/\s+/g, " ").trim();
    if (!clean) return [];
    const sentences = clean.match(/[^.!?]+[.!?]+|[^.!?]+$/g)?.map((s) => s.trim()).filter(Boolean) ?? [clean];
    const chunks: string[] = [];
    let cur = "";
    for (const s of sentences) {
      if (cur && (cur + " " + s).length > 220) { chunks.push(cur); cur = s; }
      else cur = cur ? cur + " " + s : s;
    }
    if (cur) chunks.push(cur);
    return chunks.slice(0, 3);
  }

  function playAudio(url: string): Promise<void> {
    return new Promise((resolve) => {
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => resolve();
      audio.onerror = () => resolve();
      void audio.play().catch(() => resolve());
    });
  }

  async function speak(text: string) {
    const gen = ++speakGen.current;
    const chunks = speechChunks(text);
    if (!chunks.length) return;
    const fallback = () => {
      try { const u = new SpeechSynthesisUtterance(text.slice(0, 280)); window.speechSynthesis?.cancel(); window.speechSynthesis?.speak(u); } catch {}
    };
    const fetchAudio = async (t: string): Promise<string> => {
      const ctrl = new AbortController();
      speakAbort.current = ctrl;
      const r = await fetch(`${API}/api/voice/speak`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: t }),
        signal: ctrl.signal,
      });
      if (!r.ok) throw new Error(String(r.status));
      const blob = await r.blob();
      if (!blob.size) throw new Error("empty audio");
      return URL.createObjectURL(blob);
    };
    try {
      setSpeaking(true);
      audioRef.current?.pause();
      let pending = fetchAudio(chunks[0]);
      for (let i = 0; i < chunks.length; i++) {
        const url = await pending;
        if (gen !== speakGen.current) { URL.revokeObjectURL(url); return; }
        if (i + 1 < chunks.length) pending = fetchAudio(chunks[i + 1]);
        await playAudio(url);
        URL.revokeObjectURL(url);
        if (gen !== speakGen.current) return;
      }
    } catch (reason: any) {
      if (reason?.name !== "AbortError" && gen === speakGen.current) fallback();
    } finally {
      if (gen === speakGen.current) setSpeaking(false);
    }
  }

  function stopSpeaking() {
    speakGen.current++;
    setSpeaking(false);
    try { speakAbort.current?.abort(); } catch {}
    speakAbort.current = null;
    if (audioRef.current) { try { audioRef.current.pause(); audioRef.current.currentTime = 0; } catch {} audioRef.current = null; }
    try { window.speechSynthesis?.cancel(); } catch {}
  }

  async function send(value: string) {
    const command = value.trim();
    if (!command) return;
    busyAbort.current?.abort();
    const ctrl = new AbortController();
    busyAbort.current = ctrl;
    setBusy(true);
    setOptions([]);
    setCaption("Thinking...");
    try {
      const response = await fetch(`${API}/api/voice/command`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: command,
          context: { tab: active, musicTarget: window.localStorage.getItem("hivedeck.musicTarget") || "" },
        }),
        signal: ctrl.signal,
      });
      const data = (await response.json()) as Reply;
      if (!response.ok) throw new Error((data as unknown as { detail?: string }).detail || "Voice command failed");
      const msg = data.response || "Done.";
      setOptions(Array.isArray(data.options) ? data.options.slice(0, 6) : []);
      showCaption(msg, 12000);
      void speak(msg);
      if (data.action?.type === "navigate" && data.action.tab) {
        const tab = data.action.tab as Tab;
        workspace.dispatch({ type: "open", tab, current: active === "Today" ? "Hardware" : active, split: false });
        void navigate({ to: "/", search: { tab } });
      }
    } catch (reason: any) {
      if (reason?.name === "AbortError") { showCaption("Stopped."); return; }
      const msg = reason instanceof Error ? reason.message : "Voice command failed";
      showCaption(msg, 5000);
    } finally {
      if (busyAbort.current === ctrl) busyAbort.current = null;
      setBusy(false);
    }
  }

  async function ensureMic(): Promise<MediaStream | null> {
    if (micStream && micStream.getTracks().some((t) => t.readyState === "live")) return micStream;
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      setMicStream(s);
      return s;
    } catch (e: any) {
      const name = String(e?.name || "");
      if (name === "NotAllowedError" || name === "SecurityError") showCaption("Microphone permission blocked.");
      else if (name === "NotFoundError") showCaption("No microphone found.");
      else showCaption("Could not access microphone.");
      return null;
    }
  }

  async function listenWithServer() {
    const stream = await ensureMic();
    if (!stream) return;
    try {
      const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus"
        : (MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "");
      const recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      const chunks: BlobPart[] = [];
      recognitionRef.current = recorder;
      setListening(true);
      showCaption("Listening...", 0);

      // simple silence detection via analyser
      const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      let heardSpeech = false;
      let lastLoud = Date.now();
      const started = Date.now();
      let floor = 0;
      let floorSamples = 0;
      const vad = window.setInterval(() => {
        if (recognitionRef.current !== recorder || recorder.state !== "recording") { window.clearInterval(vad); try { ctx.close(); } catch {} return; }
        analyser.getByteFrequencyData(data);
        const avg = data.reduce((a, b) => a + b, 0) / data.length;
        if (floorSamples < 6) { floor = (floor * floorSamples + avg) / (floorSamples + 1); floorSamples++; }
        const threshold = Math.max(6, floor + 5);
        if (avg > threshold) { heardSpeech = true; lastLoud = Date.now(); }
        // 1s of silence after speech -> auto transcribe; 8s with no speech -> give up
        if ((heardSpeech && Date.now() - lastLoud > 1000) || (!heardSpeech && Date.now() - started > 8000)) {
          window.clearInterval(vad);
          try { recorder.requestData(); recorder.stop(); } catch {}
        }
      }, 250);

      recorder.ondataavailable = (event) => { if (event.data && event.data.size > 0) chunks.push(event.data); };
      recorder.onerror = () => { window.clearInterval(vad); try { ctx.close(); } catch {} setListening(false); recognitionRef.current = null; showCaption("Voice recording failed."); };
      recorder.onstop = async () => {
        window.clearInterval(vad); try { ctx.close(); } catch {}
        recognitionRef.current = null; setListening(false); stopMic();
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        if (blob.size < 1000) { showCaption("No speech captured."); return; }
        setBusy(true); showCaption("Transcribing...", 0);
        try {
          const form = new FormData();
          form.append("file", blob, "voice.webm");
          const response = await fetch(`${API}/api/voice/transcribe`, { method: "POST", credentials: "include", body: form });
          const data = await response.json();
          if (!response.ok) throw new Error((data as any)?.detail || "Transcription failed");
          const transcript = String((data as any)?.text || "").trim();
          if (!transcript) { showCaption("I didn't catch that."); setBusy(false); return; }
          showCaption(transcript, 2000);
          setBusy(false);
          await send(transcript);
          return;
        } catch (reason) { showCaption(reason instanceof Error ? reason.message : "Voice transcription failed."); }
        finally { setBusy(false); }
      };
      recorder.start(250);
      // safety max
      window.setTimeout(() => { if (recognitionRef.current === recorder && recorder.state === "recording") { try { recorder.requestData(); recorder.stop(); } catch {} } }, 20000);
    } catch (reason) {
      setListening(false); stopMic();
      showCaption(reason instanceof Error ? reason.message : "Could not record audio.");
    }
  }

  async function listen() {
    // click while speaking => interrupt instantly
    if (speaking) {
      stopSpeaking();
      showCaption("Stopped speaking.");
      return;
    }
    // click while busy => interrupt the current task
    if (busy) {
      busyAbort.current?.abort();
      stopSpeaking();
      setBusy(false);
      setOptions([]);
      showCaption("Stopped.");
      return;
    }
    // click while listening => stop now and transcribe immediately
    if (listening) {
      clearSilence();
      const cur = recognitionRef.current;
      try {
        if (cur instanceof MediaRecorder) {
          if (cur.state === "recording") cur.requestData();
          cur.stop();
        } else if (cur && typeof cur.stop === "function") {
          cur.stop(); // browser STT onend sends what was heard
        }
      } catch {}
      showCaption("Transcribing...", 0);
      return;
    }

    lastHeardRef.current = "";
    setOptions([]);
    // If the orb overlay is already showing an answer, a fresh click closes it.
    if (orbOpen) { closeOrb(); showCaption("Closed."); return; }
    openOrb();
    await ensureMic(); // warm up mic permission for glow + fallback

    const Speech = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Speech) { await listenWithServer(); return; }

    try {
      const recognition = new Speech();
      recognitionRef.current = recognition;
      recognition.lang = "en-US";
      recognition.interimResults = true;
      recognition.continuous = true; // keep listening until silence
      recognition.onstart = () => { setListening(true); showCaption("Listening...", 0); armSilence(() => { try { recognition.stop(); } catch {} }, 8000); };
      recognition.onend = () => {
        clearSilence();
        const was = recognitionRef.current === recognition;
        recognitionRef.current = null;
        setListening(false);
        stopMic();
        // if we captured something but didn't send (silence stop), send it
        if (was && lastHeardRef.current.trim()) {
          const t = lastHeardRef.current.trim();
          lastHeardRef.current = "";
          void send(t);
        }
      };
      recognition.onerror = (event: any) => {
        clearSilence();
        const code = String(event?.error || "unknown");
        if (code === "network" || code === "service-not-allowed") {
          recognitionRef.current = null; setListening(false);
          void listenWithServer();
          return;
        }
        recognitionRef.current = null; setListening(false); stopMic();
        if (code === "not-allowed") showCaption("Microphone permission blocked.");
        else if (code === "no-speech") showCaption("No speech heard. Try again.");
        else if (code === "audio-capture") showCaption("No microphone found.");
        else if (code !== "aborted") showCaption(`Voice input failed (${code}).`);
      };
      recognition.onresult = (event: any) => {
        let finalText = "";
        let interim = "";
        for (let i = 0; i < event.results.length; i++) {
          const result = event.results[i];
          const transcript = String(result?.[0]?.transcript || "");
          if (result.isFinal) finalText += transcript + " ";
          else interim += transcript;
        }
        const live = (finalText + interim).trim();
        if (live) { lastHeardRef.current = live; showCaption(live, 0); }
        // 3s silence after last speech result => auto send
        armSilence(() => {
          try { recognition.stop(); } catch {}
        }, 1000);
      };
      recognition.start();
    } catch (reason) {
      recognitionRef.current = null; setListening(false); stopMic();
      showCaption(reason instanceof Error ? reason.message : "Could not start voice input.");
    }
  }

  const activeGlow = listening || busy;

  return (
    <>
      {orbOpen && typeof document !== "undefined" && createPortal(
        <div className="fixed inset-0 z-[100] overflow-hidden" style={{ background: "rgba(11,11,13,0.35)", backdropFilter: "blur(10px) saturate(0.8)", WebkitBackdropFilter: "blur(10px) saturate(0.8)" }}>
          {(() => {
            const cx = typeof window !== "undefined" ? window.innerWidth / 2 : 0;
            const cy = typeof window !== "undefined" ? window.innerHeight / 2 : 0;
            const dx = pos.x + 36 - cx;
            const dy = pos.y + 36 - cy;
            return (
              <div className="grid h-full w-full place-items-center">
                <div
                  className="grid place-items-center"
                  style={{
                    width: 360,
                    height: 360,
                    transform: zoomed ? "translate(0, 0) scale(1)" : `translate(${dx}px, ${dy}px) scale(0.16)`,
                    transition: "transform 750ms cubic-bezier(.22,1,.36,1)",
                  }}
                >
                  <button
                    type="button"
                    onClick={() => void listen()}
                    aria-label={listening ? "Start transcribing" : busy || speaking ? "Interrupt" : "Close voice mode"}
                    className="grid place-items-center rounded-full outline-none focus-visible:ring-2 focus-visible:ring-neutral-500"
                  >
                    <BigThinkingOrb
                      state={busy ? "solving" : listening ? "listening" : speaking ? "composing" : "breathing"}
                      size={360}
                      dark
                    />
                  </button>
                </div>
                <p className="pointer-events-none absolute bottom-40 font-mono text-[11px] uppercase tracking-[0.35em] text-neutral-400">
                  {listening ? "Listening - tap to transcribe" : busy ? "Thinking - tap to interrupt" : speaking ? "Speaking - tap to interrupt" : "Ready"}
                </p>
              </div>
            );
          })()}
        </div>,
        document.body,
      )}

      <div className="pointer-events-none fixed inset-x-0 bottom-0 z-30">
        <VoiceBeam stream={micStream} processing={busy} active={activeGlow} type="mobile" colorVariant="ocean" strength={activeGlow ? 1 : 0}>
          <div style={{ height: 72, width: "100%" }} />
        </VoiceBeam>
      </div>

      {(caption || options.length > 0) && (
        <div className="fixed inset-x-0 bottom-24 z-[110] flex flex-col items-center gap-2 px-4">
          {caption && <div className="pointer-events-none max-w-xl rounded-full border border-border bg-background px-4 py-2 text-center text-xs text-foreground shadow-lg">{caption}</div>}
          {options.length > 0 && (
            <div className="flex flex-wrap justify-center gap-2">
              {options.map((opt) => (
                <button key={opt} type="button" onClick={() => { setOptions([]); showCaption(opt, 1500); void send(opt); }} className="rounded-full border border-primary/40 bg-background/90 px-3 py-1.5 text-xs text-foreground shadow hover:border-primary hover:bg-primary/10">
                  {opt}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {!orbOpen && (
      <button
        type="button"
        onClick={() => { if (dragRef.current?.moved) { if (dragRef.current) dragRef.current.moved = false; return; } void listen(); }}
        onPointerDown={(e) => {
          const target = e.currentTarget as HTMLButtonElement;
          target.setPointerCapture?.(e.pointerId);
          dragRef.current = { dx: e.clientX - pos.x, dy: e.clientY - pos.y, dragging: true, moved: false };
        }}
        onPointerMove={(e) => {
          const d = dragRef.current; if (!d?.dragging) return;
          const nx = Math.min(window.innerWidth - 76, Math.max(4, e.clientX - d.dx));
          const ny = Math.min(window.innerHeight - 76, Math.max(4, e.clientY - d.dy));
          if (Math.abs(nx - pos.x) > 2 || Math.abs(ny - pos.y) > 2) d.moved = true;
          setPos({ x: nx, y: ny });
        }}
        onPointerUp={() => {
          const d = dragRef.current; if (d?.dragging) { try { localStorage.setItem("hivedeck.voiceBtnPos", JSON.stringify(pos)); } catch {} }
          if (dragRef.current) dragRef.current.dragging = false;
        }}
        title={busy ? "Stop" : listening ? "Stop listening" : "Talk to Hivedeck (drag to move)"}
        aria-label={busy ? "Stop" : listening ? "Stop listening" : "Talk to Hivedeck"}
        style={{ left: pos.x, top: pos.y, touchAction: "none" }}
        className={cn(
          "fixed z-[110] grid place-items-center rounded-full border shadow-lg transition-shadow",
          "h-[72px] w-[72px] border-border bg-card hover:border-primary cursor-grab active:cursor-grabbing",
          activeGlow && "border-primary/60 shadow-[0_0_30px_rgba(34,211,238,0.25)]"
        )}
      >
        <ThinkingOrb state={busy ? "solving" : listening ? "listening" : "breathing"} size={64} theme="auto" />
      </button>
      )}
    </>
  );
}
