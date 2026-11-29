import { useState } from "react";
import Wheel from "@uiw/react-color-wheel";
import { hexToHsva, hsvaToHex } from "@uiw/color-convert";
import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { normalizeHex } from "@/lib/led-color";

export function LedColorPicker({ value, onChange, onApply, canApply, busy }: {
  value: string; onChange: (hex: string) => void; onApply: () => void; canApply: boolean; busy: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const color = normalizeHex(value) ?? "FFFFFF";
  const hsva = hexToHsva(`#${color}`);
  return <div className="grid items-center gap-7 border-y border-border py-6 sm:grid-cols-[240px_1fr]">
    <div className="mx-auto" aria-label="LED color wheel"><Wheel width={240} height={240} color={hsva} onChange={(result) => onChange(result.hex.replace("#", "").toUpperCase())} /></div>
    <div className="min-w-0 space-y-5">
      <div className="flex items-center gap-3"><span className="h-12 w-12 shrink-0 rounded-md border border-border" style={{ backgroundColor: `#${color}` }} /><div><p className="font-mono text-[10px] uppercase text-muted-foreground">Selected hex</p><output aria-label="Selected hex" className="font-mono text-2xl">#{color}</output></div><Button variant="ghost" size="icon" className="ml-auto h-11 w-11" aria-label="Copy hex" onClick={async () => { try { await navigator.clipboard.writeText(`#${color}`); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { setCopied(false); } }}>{copied ? <Check /> : <Copy />}</Button></div>
      <label className="block space-y-2"><span className="font-mono text-[10px] uppercase text-muted-foreground">Hex color</span><Input aria-label="Hex color" value={value} onChange={(event) => onChange(event.target.value)} className="h-11 font-mono" maxLength={7} /></label>
      <div className="space-y-3"><p className="font-mono text-[10px] uppercase text-muted-foreground">Color value · {Math.round(hsva.v)}%</p><Slider aria-label="Color value" value={[hsva.v]} min={0} max={100} onValueChange={(values) => { const v = values[0]; if (v !== undefined) onChange(hsvaToHex({ ...hsva, v }).replace("#", "").toUpperCase()); }} /></div>
      <Button className="h-12 w-full sm:w-auto" disabled={!canApply || busy || !normalizeHex(value)} onClick={onApply}><Check />{busy ? "Applying…" : "Apply color"}</Button>
    </div>
  </div>;
}