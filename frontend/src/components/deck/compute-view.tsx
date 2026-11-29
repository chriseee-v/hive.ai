import { useState } from "react";
import { toast } from "sonner";

const copy = (text: string, label: string) =>
  navigator.clipboard.writeText(text).then(() => toast.success(`${label} copied`)).catch(() => toast.error("Copy failed"));

function Card({ title, kicker, children }: { title: string; kicker: string; children: React.ReactNode }) {
  return (
    <div className="border border-border bg-card p-5">
      <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">{kicker}</div>
      <h2 className="mt-1 text-lg font-semibold">{title}</h2>
      <div className="mt-3 space-y-3 text-sm">{children}</div>
    </div>
  );
}

function Block({ label, text }: { label: string; text: string }) {
  return (
    <div>
      <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div>
      <div className="mt-1 flex items-start gap-2">
        <pre className="min-w-0 flex-1 overflow-x-auto border border-border bg-background p-2 font-mono text-[10px] whitespace-pre-wrap">{text}</pre>
        <button onClick={() => copy(text, label)} className="shrink-0 border border-border px-2 py-1 font-mono text-[10px]">copy</button>
      </div>
    </div>
  );
}

export function ComputeView() {
  const [open, setOpen] = useState<"kaggle" | "colab" | "idx" | "fly">("kaggle");

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
      <div className="border border-border bg-card p-4 text-sm text-muted-foreground">
        These are external free-tier resources. Hivedeck does not provision them automatically — use the commands below,
        then point your workflows or notebooks at the deck API. No credentials are stored here yet.
      </div>

      <div className="flex flex-wrap gap-2">
        {(["kaggle", "colab", "idx", "fly"] as const).map((k) => (
          <button key={k} onClick={() => setOpen(k)}
            className={`border px-4 py-2 font-mono text-[11px] ${open === k ? "bg-foreground text-background" : "border-border"}`}>
            {k === "idx" ? "Google IDX" : k === "fly" ? "Fly.io / Railway" : k.toUpperCase()}
          </button>
        ))}
      </div>

      {open === "kaggle" && (
        <Card kicker="GPU WORKER · FREE" title="Kaggle Notebooks">
          <p>Up to 30 hours/week of dual NVIDIA T4 GPUs (32 GB VRAM) after phone verification. No card required. Best for ML/AI jobs, not a persistent server.</p>
          <Block label="1. Install CLI on your machine" text="pip install kaggle" />
          <Block label="2. Put kaggle.json in ~/.kaggle (mode 600)" text="mkdir -p ~/.kaggle && cp /path/to/kaggle.json ~/.kaggle/ && chmod 600 ~/.kaggle/kaggle.json" />
          <Block label="3. Call the deck from a notebook" text="import requests\nBASE='https://hivedeck.perch-kingsnake.ts.net'\nprint(requests.get(BASE+'/api/machines', auth=('chris.hive','chris_001')).json())" />
          <p className="text-xs text-muted-foreground">Notebooks stop when idle; use them for on-demand inference or training triggered from an n8n workflow.</p>
        </Card>
      )}

      {open === "colab" && (
        <Card kicker="GPU WORKER · FREE" title="Google Colab">
          <p>Free tier GPUs/TPUs with time limits. Good for quick experiments; sessions disconnect after inactivity.</p>
          <Block label="1. Enable GPU" text="Runtime → Change runtime type → Hardware accelerator: GPU" />
          <Block label="2. Call the deck" text="import requests\nB='https://hivedeck.perch-kingsnake.ts.net'\nr=requests.get(B+'/api/status', auth=('chris.hive','chris_001'))\nprint(r.status_code, r.text[:200])" />
          <Block label="3. Persist results to Supabase instead of the notebook" text="# Use SUPABASE_URL + SUPABASE_PUBLISHABLE_KEY from your Hivedeck .env" />
        </Card>
      )}

      {open === "idx" && (
        <Card kicker="BACKUP HOST · FREE" title="Google IDX / Cloud Dev Environments">
          <p>Free cloud dev workspace (up to 8 CPU cores / 32 GB RAM in supported setups). Useful as a secondary dev or fallback host.</p>
          <Block label="1. Clone the deck repo" text="git clone https://github.com/chriseee-v/hive.ai.git\ncd hive.ai/backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt" />
          <Block label="2. Run a local backend" text="uvicorn app.main:app --host 0.0.0.0 --port 8001" />
          <Block label="3. Point it at the same hub" text="export HUB_URL=https://hivedeck.perch-kingsnake.ts.net:8787\nexport PAIRING_CODE=<from the Connect tab invite>" />
          <p className="text-xs text-muted-foreground">Keep the EC2 instance as primary; IDX is a backup/dev environment, not a replacement for always-on services.</p>
        </Card>
      )}

      {open === "fly" && (
        <Card kicker="BACKUP HOST · FREE" title="Fly.io / Railway">
          <p>Small free resource allowances; can host the n8n container or a lightweight agent. Sleep policies apply, so not ideal for always-on control.</p>
          <Block label="n8n on Fly.io" text="fly launch --image docker.n8n.io/n8nio/n8n\nfly volumes create n8n_data --size 1\nfly deploy" />
          <Block label="Point webhooks at the deck" text="N8N_WEBHOOK_URL=https://hivedeck.perch-kingsnake.ts.net:5680/" />
          <p className="text-xs text-muted-foreground">Your n8n instance on EC2 is already always-on and uses no third-party free tier.</p>
        </Card>
      )}
    </section>
  );
}
