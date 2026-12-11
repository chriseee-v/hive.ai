import { useEffect, useRef, useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { VoiceBeam } from "voice-glow";
import { ThinkingOrb } from "thinking-orbs";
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
  const [caption, setCaption] = useState("");
  const [options, setOptions] = useState<string[]>([]);
  const [micStream, setMicStream] = useState<MediaStream | null>(null);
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
  const lastHeardRef = useRef("");

  const showCaption = (text: string, ms = 5000) => {
    setCaption(text);
    if (captionTimer.current) window.clearTimeout(captionTimer.current);
    if (ms > 0) captionTimer.current = window.setTimeout(() => setCaption(""), ms);
  };

  const clearSilence = () => { if (silenceTimer.current) { window.clearTimeout(silenceTimer.current); silenceTimer.current = null; } };
  const armSilence = (fn: () => void, ms = 3000) => { clearSilence(); silenceTimer.current = window.setTimeout(fn, ms); };

  const stopMic = () => {
    setMicStream((s) => { s?.getTracks().forEach((t) => t.stop()); return null; });
  };

  useEffect(() => () => {
    clearSilence();
    if (captionTimer.current) window.clearTimeout(captionTimer.current);
    try { recognitionRef.current?.abort?.(); } catch {}
    try { recognitionRef.current?.stop?.(); } catch {}
    busyAbort.current?.abort();
  }, []);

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
      try { const u = new SpeechSynthesisUtterance(msg.slice(0, 280)); window.speechSynthesis?.cancel(); window.speechSynthesis?.speak(u); } catch {}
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
      const vad = window.setInterval(() => {
        if (recognitionRef.current !== recorder || recorder.state !== "recording") { window.clearInterval(vad); try { ctx.close(); } catch {} return; }
        analyser.getByteFrequencyData(data);
        const avg = data.reduce((a, b) => a + b, 0) / data.length;
        if (avg > 18) { heardSpeech = true; lastLoud = Date.now(); }
        if (heardSpeech && Date.now() - lastLoud > 3000) {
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
    // click while busy => stop current task/tts
    if (busy) {
      busyAbort.current?.abort();
      try { window.speechSynthesis?.cancel(); } catch {}
      setBusy(false);
      setOptions([]);
      showCaption("Stopped.");
      return;
    }
    // click while listening => stop listening
    if (listening) {
      clearSilence();
      const cur = recognitionRef.current;
      try {
        if (cur && typeof cur.abort === "function") cur.abort();
        else if (cur && typeof cur.stop === "function") { if (cur.state === "recording") { try { cur.requestData(); } catch {} } cur.stop(); }
      } catch {}
      recognitionRef.current = null;
      setListening(false);
      stopMic();
      showCaption("Stopped.");
      return;
    }

    lastHeardRef.current = "";
    setOptions([]);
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
        }, 3000);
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
      <div className="pointer-events-none fixed inset-x-0 bottom-0 z-30">
        <VoiceBeam stream={micStream} processing={busy} active={activeGlow} type="mobile" colorVariant="ocean" strength={activeGlow ? 1 : 0}>
          <div style={{ height: 72, width: "100%" }} />
        </VoiceBeam>
      </div>

      {(caption || options.length > 0) && (
        <div className="fixed inset-x-0 bottom-24 z-40 flex flex-col items-center gap-2 px-4">
          {caption && <div className="pointer-events-none max-w-xl rounded-full border border-border/60 bg-background/80 px-4 py-2 text-center text-xs text-foreground shadow-lg backdrop-blur">{caption}</div>}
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
          "fixed z-40 grid place-items-center rounded-full border shadow-lg transition-shadow",
          "h-[72px] w-[72px] border-border bg-card/90 backdrop-blur hover:border-primary cursor-grab active:cursor-grabbing",
          activeGlow && "border-primary/60 shadow-[0_0_30px_rgba(34,211,238,0.25)]"
        )}
      >
        <ThinkingOrb state={busy ? "solving" : listening ? "listening" : "breathing"} size={64} theme="auto" />
      </button>
    </>
  );
}
