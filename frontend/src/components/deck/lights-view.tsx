import { useCallback, useEffect, useState } from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { toast } from "sonner";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

type LightsState = {
  available: boolean;
  device?: string | null;
  name?: string | null;
  color?: string;
  brightness?: number;
  on?: boolean;
  error?: string;
  grb?: boolean;
  connected?: boolean;
  reactive?: boolean;
  reactiveError?: string | null;
};

const PRESETS: { label: string; color: string }[] = [
  { label: "Red", color: "ff0000" },
  { label: "Green", color: "00ff00" },
  { label: "Blue", color: "0000ff" },
  { label: "White", color: "ffffff" },
  { label: "Warm", color: "ffaa33" },
  { label: "Purple", color: "aa00ff" },
  { label: "Cyan", color: "00ffff" },
  { label: "Off", color: "000000" },
];

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, init);
  const data = (await res.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!res.ok) throw new Error(data?.detail || data?.error || `Request failed (${res.status})`);
  return data as T;
}

const post = (body: unknown) =>
  call("/api/lights", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export function LightsView() {
  const [state, setState] = useState<LightsState | null>(null);
  const [loading, setLoading] = useState(false);
  const [colorInput, setColorInput] = useState("");
  const [grb, setGrb] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const data = await call<LightsState>("/api/lights");
      setState(data);
      if (data.color) setColorInput(data.color);
      if (typeof data.grb === "boolean") setGrb(data.grb);
    } catch (e) {
      setState({ available: false, error: (e as Error).message });
    }
  }, []);

  useEffect(() => {
    // Auto-connect on mount
    (async () => {
      try { await post({ op: "connect", grb }); } catch { /* ignore */ }
      await refresh();
    })();
    const id = setInterval(refresh, 5000);
    return () => clearInterval(id);
  }, [refresh]);

  const act = async (body: unknown, msg?: string) => {
    setLoading(true);
    try {
      await post({ ...(body as object), grb });
      if (msg) toast.success(msg);
      await refresh();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const toggleGrb = async (val: boolean) => {
    setGrb(val);
    try {
      await post({ op: "grb", value: val, grb: val });
      toast.success(val ? "GRB mode on" : "RGB mode on");
      await refresh();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const on = state?.on ?? false;
  const color = state?.color ?? "ffffff";
  const brightness = state?.brightness ?? 255;

  return (
    <div className="space-y-4 p-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            <span>Lights</span>
            <span className="text-xs text-muted-foreground">
              {state?.available ? (state?.name || state?.device || "connected") : "unavailable"}
            </span>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {!state?.available ? (
            <p className="text-sm text-destructive">{state?.error || "Light controller not available."}</p>
          ) : null}
          {state?.reactiveError ? (
            <p className="text-sm text-amber-400">Reactive: {state.reactiveError}</p>
          ) : null}

          <div className="flex items-center gap-3">
            <div
              className="h-12 w-12 rounded-lg border shadow-inner"
              style={{ backgroundColor: `#${color}` }}
            />
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled={loading || !state?.available} onClick={() => act({ op: "connect" }, "Connecting...")}>
                Connect
              </Button>
              <Button size="sm" disabled={loading || !state?.available} onClick={() => act({ op: "on" }, "Lights on")}>
                On
              </Button>
              <Button size="sm" variant="outline" disabled={loading || !state?.available} onClick={() => act({ op: "off" }, "Lights off")}>
                Off
              </Button>
              <Button
                size="sm"
                variant={state?.reactive ? "default" : "outline"}
                disabled={loading || !state?.available}
                onClick={() => act({ op: "reactive", action: state?.reactive ? "stop" : "start" }, state?.reactive ? "Reactive stopped" : "Reactive started")}
              >
                {state?.reactive ? "Stop Reactive" : "Music Reactive"}
              </Button>
            </div>
            <span className="text-xs text-muted-foreground">{on ? "on" : "off"}</span>
          </div>

          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">Colour wheel</label>
            <input
              type="color"
              value={`#${color}`}
              disabled={loading || !state?.available}
              onChange={(e) => {
                const c = e.target.value.replace("#", "");
                setColorInput(c);
                act({ op: "color", color: c }, "Colour set");
              }}
              className="h-24 w-full cursor-pointer rounded-lg border bg-transparent"
            />
          </div>

          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">Presets</label>
            <div className="flex flex-wrap gap-2">
              {PRESETS.map((p) => (
                <Button
                  key={p.label}
                  size="sm"
                  variant="outline"
                  disabled={loading || !state?.available}
                  onClick={() => act({ op: "color", color: p.color }, p.label)}
                  className="gap-2"
                >
                  <span className="inline-block h-3 w-3 rounded-full border" style={{ backgroundColor: `#${p.color}` }} />
                  {p.label}
                </Button>
              ))}
            </div>
            <div className="flex items-center gap-2 pt-2">
              <input
                type="checkbox"
                id="grb-toggle"
                checked={grb}
                onChange={(e) => toggleGrb(e.target.checked)}
                disabled={loading || !state?.available}
              />
              <label htmlFor="grb-toggle" className="text-xs text-muted-foreground">
                Swap R/G (GRB strip) — turn on if red/green are swapped
              </label>
            </div>
            <div className="flex gap-2">
              <Input
                value={colorInput}
                onChange={(e) => setColorInput(e.target.value)}
                placeholder="RRGGBB"
                className="font-mono text-xs"
              />
              <Button
                size="sm"
                disabled={loading || !state?.available}
                onClick={() => act({ op: "color", color: colorInput }, "Colour set")}
              >
                Set
              </Button>
            </div>
          </div>

          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">Brightness: {brightness}</label>
            <Slider
              min={0}
              max={255}
              step={1}
              value={[brightness]}
              onValueChange={(v) => setState((s) => (s ? { ...s, brightness: v[0] as number } : s))}
              onValueCommit={(v) => act({ op: "brightness", level: v[0] })}
              disabled={loading || !state?.available}
            />
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
