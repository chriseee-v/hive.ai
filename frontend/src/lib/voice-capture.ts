import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

/** Shared Hivedeck voice capture: browser mic -> local Whisper via backend STT. */
export async function captureVoice(onStatus?: (message: string) => void): Promise<string> {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone is not available in this browser.");
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const stop = () => stream.getTracks().forEach((t) => t.stop());
  try {
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus"
      : (MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "");
    const recorder = mime ? new MediaRecorder(stream, { mimeType: mime, audioBitsPerSecond: 32000 }) : new MediaRecorder(stream);
    const chunks: BlobPart[] = [];
    recorder.ondataavailable = (e) => { if (e.data && e.data.size > 0) chunks.push(e.data); };

    const transcript = await new Promise<string>((resolve, reject) => {
      let done = false;
      const finish = async () => {
        if (done) return;
        done = true;
        clearInterval(vad);
        clearTimeout(maxTimer);
        try { recorder.stop(); } catch {}
      };
      recorder.onstop = async () => {
        stop();
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        if (blob.size < 800) { reject(new Error("No speech captured.")); return; }
        onStatus?.("Transcribing...");
        try {
          const form = new FormData();
          form.append("file", blob, "voice.webm");
          const res = await fetch(`${API}/api/voice/transcribe`, { method: "POST", credentials: "include", body: form });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error((data as any)?.detail || "Transcription failed");
          const text = String((data as any)?.text || "").trim();
          if (!text) throw new Error("I didn't catch that.");
          resolve(text);
        } catch (e) { reject(e); }
      };
      recorder.onerror = () => { if (!done) { done = true; clearInterval(vad); clearTimeout(maxTimer); stop(); reject(new Error("Voice recording failed.")); } };

      // Fast voice-activated stop: 1.2s after speech ends.
      const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
      const ctx = new AudioCtx();
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      let heard = false;
      let lastLoud = Date.now();
      const vad = window.setInterval(() => {
        analyser.getByteFrequencyData(data);
        const avg = data.reduce((a, b) => a + b, 0) / data.length;
        if (avg > 14) { heard = true; lastLoud = Date.now(); }
        if (heard && Date.now() - lastLoud > 1200) { void finish(); }
      }, 120);
      const maxTimer = window.setTimeout(() => void finish(), 15000);
      recorder.start(120);
      onStatus?.("Listening...");
    });
    return transcript;
  } finally { stop(); }
}
