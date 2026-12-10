import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { pill } from "@/components/deck/parts";
import { commandCentreApi } from "@/lib/command-centre-api";
import { identityHeaders } from "@/lib/identity";

const API = commandCentreApi();

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const auth = await identityHeaders().catch(() => ({} as Record<string, string>));
  const response = await fetch(`${API}${path}`, {
    credentials: "include",
    ...init,
    headers: { ...auth, ...(init?.headers as Record<string, string> | undefined) },
  });
  const data = (await response.json().catch(() => ({}))) as { detail?: string };
  if (!response.ok) throw new Error(data?.detail || `Request failed (${response.status})`);
  return data as T;
}

const post = <T,>(path: string, body: unknown) =>
  call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
const money = (value: number, currency = "GBP") =>
  `${currency === "GBP" ? "£" : currency + " "}${value.toFixed(2)}`;
const field =
  "h-11 w-full border border-border bg-background px-3 text-sm outline-none focus:border-primary";
const card = "border border-border bg-card p-5";
const kicker = "font-mono text-[11px] tracking-widest text-muted-foreground";

function ErrorBar({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
      {message}
    </div>
  );
}

/* ------------------------------------------------------------------ money */

type Bill = {
  id: string;
  label: string;
  amount: number;
  currency: string;
  cadence: string;
  due: string;
  days_until: number;
  status: string;
  card_id?: string;
  card?: Card | null;
  url?: string;
  notes?: string;
  active: boolean;
};
type Card = { id: string; label: string; last4: string; kind: string };
type PaymentsView = {
  payments: Bill[];
  cards: Card[];
  due_soon: Bill[];
  monthly_total: number;
  today: string;
};
type SpendingEntry = {
  id: string;
  date: string;
  amount: number;
  merchant: string;
  category: string;
  source: string;
};
type SpendingView = {
  entries: SpendingEntry[];
  month: string;
  month_total: number;
  by_category: { category: string; amount: number }[];
  count: number;
};

const CADENCES = ["monthly", "weekly", "quarterly", "yearly", "once"];

export function MoneyView() {
  const [bills, setBills] = useState<PaymentsView | null>(null);
  const [spending, setSpending] = useState<SpendingView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    label: "",
    amount: "",
    cadence: "monthly",
    due: new Date().toISOString().slice(0, 10),
    card_id: "",
    url: "",
  });
  const [cardForm, setCardForm] = useState({ label: "", last4: "" });
  const [importing, setImporting] = useState(false);

  const load = useCallback(async () => {
    try {
      const [p, s] = await Promise.all([
        call<PaymentsView>("/api/payments"),
        call<SpendingView>("/api/spending?days=62"),
      ]);
      setBills(p);
      setSpending(s);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Money data is unavailable");
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 15000);
    return () => clearInterval(timer);
  }, [load]);

  const act = async (body: Record<string, unknown>, message: string) => {
    setBusy(true);
    try {
      await post("/api/payments/action", body);
      toast.success(message);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save");
    } finally {
      setBusy(false);
    }
  };

  const addBill = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!form.label.trim()) return;
    await act(
      { op: "payment.save", payment: { ...form, amount: Number(form.amount || 0) } },
      "Bill saved",
    );
    setForm({
      label: "",
      amount: "",
      cadence: "monthly",
      due: new Date().toISOString().slice(0, 10),
      card_id: "",
      url: "",
    });
  };

  const addCard = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!cardForm.label.trim()) return;
    await act({ op: "card.save", card: cardForm }, "Card saved");
    setCardForm({ label: "", last4: "" });
  };

  const importCsv = async (file: File) => {
    setImporting(true);
    try {
      const csv = await file.text();
      const result = await post<{ added: number; duplicates: number; skipped: number }>(
        "/api/spending/import",
        { csv },
      );
      toast.success(
        `Imported ${result.added} rows${result.duplicates ? ` · ${result.duplicates} duplicates skipped` : ""}${result.skipped ? ` · ${result.skipped} unreadable` : ""}`,
      );
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Import failed");
    } finally {
      setImporting(false);
    }
  };

  const topCategory = spending?.by_category[0]?.amount ?? 0;

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />
      <div className="grid gap-4 @5xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className={card}>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <div className={kicker}>RECURRING BILLS</div>
              <div className="mt-1 text-sm text-muted-foreground">
                {bills?.payments.length ?? 0} tracked · {money(bills?.monthly_total ?? 0)} per month
              </div>
            </div>
            {!!bills?.due_soon.length && (
              <span className={cn(pill, "bg-primary text-primary-foreground")}>
                {bills.due_soon.length} due within a week
              </span>
            )}
          </div>
          <div className="space-y-2">
            {(bills?.payments ?? []).map((bill) => (
              <div
                key={bill.id}
                className="flex flex-wrap items-center gap-3 border border-border bg-background p-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-semibold">{bill.label}</span>
                    <span
                      className={cn(
                        "font-mono text-[10px] uppercase",
                        bill.status === "overdue"
                          ? "text-destructive"
                          : bill.status === "due"
                            ? "text-primary"
                            : "text-muted-foreground",
                      )}
                    >
                      {bill.status === "scheduled" ? bill.cadence : bill.status}
                    </span>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                    {bill.due} ·{" "}
                    {bill.days_until < 0
                      ? `${Math.abs(bill.days_until)}d late`
                      : `in ${bill.days_until}d`}
                    {bill.card
                      ? ` · ${bill.card.label}${bill.card.last4 ? ` ·${bill.card.last4}` : ""}`
                      : ""}
                  </div>
                </div>
                <span className="font-mono text-sm">{money(bill.amount, bill.currency)}</span>
                <DeckButton
                  disabled={busy}
                  onClick={() =>
                    void act({ op: "payment.paid", id: bill.id }, `${bill.label} marked paid`)
                  }
                  className={cn(pill, "bg-primary text-primary-foreground")}
                >
                  Paid
                </DeckButton>
                <DeckButton
                  disabled={busy}
                  onClick={() => void act({ op: "payment.delete", id: bill.id }, "Bill removed")}
                  className={cn(pill, "border border-border bg-background")}
                >
                  Remove
                </DeckButton>
              </div>
            ))}
            {!bills?.payments.length && (
              <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                No bills tracked yet. Add the first one on the right.
              </div>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <form onSubmit={addBill} className={card}>
            <div className={kicker}>ADD BILL</div>
            <div className="mt-3 space-y-2">
              <input
                value={form.label}
                onChange={(e) => setForm({ ...form, label: e.target.value })}
                placeholder="Label (e.g. Rent)"
                className={field}
              />
              <div className="flex gap-2">
                <input
                  value={form.amount}
                  onChange={(e) => setForm({ ...form, amount: e.target.value })}
                  placeholder="Amount"
                  inputMode="decimal"
                  className={field}
                />
                <select
                  value={form.cadence}
                  onChange={(e) => setForm({ ...form, cadence: e.target.value })}
                  className={cn(field, "w-32")}
                >
                  {CADENCES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <input
                type="date"
                value={form.due}
                onChange={(e) => setForm({ ...form, due: e.target.value })}
                className={field}
              />
              <select
                value={form.card_id}
                onChange={(e) => setForm({ ...form, card_id: e.target.value })}
                className={field}
              >
                <option value="">No card</option>
                {(bills?.cards ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                    {c.last4 ? ` ·${c.last4}` : ""}
                  </option>
                ))}
              </select>
              <DeckButton
                disabled={busy || !form.label.trim()}
                className={cn(pill, "w-full bg-primary text-primary-foreground")}
              >
                Save bill
              </DeckButton>
            </div>
          </form>

          <form onSubmit={addCard} className={card}>
            <div className={kicker}>CARDS</div>
            <div className="mt-2 space-y-1">
              {(bills?.cards ?? []).map((c) => (
                <div key={c.id} className="flex items-center justify-between text-sm">
                  <span>{c.label}</span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {c.last4 ? `•••• ${c.last4}` : "—"}
                  </span>
                </div>
              ))}
              {!bills?.cards.length && (
                <div className="text-xs text-muted-foreground">
                  Only a label and last four digits are stored.
                </div>
              )}
            </div>
            <div className="mt-3 flex gap-2">
              <input
                value={cardForm.label}
                onChange={(e) => setCardForm({ ...cardForm, label: e.target.value })}
                placeholder="Card label"
                className={field}
              />
              <input
                value={cardForm.last4}
                onChange={(e) =>
                  setCardForm({ ...cardForm, last4: e.target.value.replace(/\D/g, "").slice(0, 4) })
                }
                placeholder="1234"
                inputMode="numeric"
                className={cn(field, "w-24")}
              />
            </div>
            <DeckButton
              disabled={busy || !cardForm.label.trim()}
              className={cn(pill, "mt-2 w-full border border-border bg-background")}
            >
              Save card
            </DeckButton>
          </form>
        </div>
      </div>

      <div className={card}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className={kicker}>SPENDING · {spending?.month ?? "THIS MONTH"}</div>
            <div className="mt-1 text-3xl font-semibold">{money(spending?.month_total ?? 0)}</div>
            <div className="mt-1 text-sm text-muted-foreground">
              {spending?.count ?? 0} rows in the last 62 days
            </div>
          </div>
          <label
            className={cn(
              pill,
              "cursor-pointer bg-primary text-primary-foreground",
              importing && "opacity-60",
            )}
          >
            {importing ? "Importing…" : "Import bank CSV"}
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void importCsv(file);
                e.target.value = "";
              }}
            />
          </label>
        </div>
        <div className="mt-5 grid gap-4 @3xl:grid-cols-2">
          <div>
            <div className={kicker}>BY CATEGORY</div>
            <div className="mt-2 space-y-2">
              {(spending?.by_category ?? []).slice(0, 8).map((row) => (
                <div key={row.category}>
                  <div className="flex justify-between text-xs">
                    <span className="capitalize">{row.category}</span>
                    <span className="font-mono text-muted-foreground">{money(row.amount)}</span>
                  </div>
                  <div className="mt-1 h-1.5 bg-border">
                    <div
                      className="h-full bg-primary"
                      style={{
                        width: `${topCategory ? Math.max(3, (row.amount / topCategory) * 100) : 0}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
              {!spending?.by_category.length && (
                <div className="text-xs text-muted-foreground">
                  Import a statement to see categories.
                </div>
              )}
            </div>
          </div>
          <div>
            <div className={kicker}>RECENT</div>
            <div className="mt-2 max-h-64 space-y-1 overflow-y-auto pr-1">
              {(spending?.entries ?? []).slice(0, 20).map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-center gap-2 border-b border-border py-1.5 text-sm"
                >
                  <span className="w-20 shrink-0 font-mono text-[11px] text-muted-foreground">
                    {entry.date}
                  </span>
                  <span className="min-w-0 flex-1 truncate">{entry.merchant}</span>
                  <span className="font-mono text-xs">{money(entry.amount)}</span>
                </div>
              ))}
              {!spending?.entries.length && (
                <div className="text-xs text-muted-foreground">No spending rows yet.</div>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ hours */

type HoursEntry = {
  id: string;
  project: string;
  note: string;
  status: "running" | "paused" | "done";
  minutes: number;
  elapsed_seconds: number;
  created_at: string;
  segments: { start: string; end?: string | null }[];
};
type HoursView = {
  active: HoursEntry | null;
  entries: HoursEntry[];
  projects: string[];
  today_minutes: number;
  week_minutes: number;
  by_day: { date: string; minutes: number }[];
  by_project: { project: string; minutes: number }[];
};

const duration = (seconds: number) => {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  return `${hours.toString().padStart(2, "0")}:${Math.floor((total % 3600) / 60)
    .toString()
    .padStart(2, "0")}:${(total % 60).toString().padStart(2, "0")}`;
};

export function HoursView() {
  const [view, setView] = useState<HoursView | null>(null);
  const [project, setProject] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);

  const load = useCallback(async () => {
    try {
      setView(await call<HoursView>("/api/hours?days=14"));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Hours data is unavailable");
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 10000);
    return () => clearInterval(timer);
  }, [load]);
  useEffect(() => {
    const timer = setInterval(() => setTick((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    const first = view?.projects[0];
    if (!project && first) setProject(first);
  }, [project, view?.projects]);

  const act = async (body: Record<string, unknown>, message: string) => {
    setBusy(true);
    try {
      await post("/api/hours/action", body);
      toast.success(message);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Timer action failed");
    } finally {
      setBusy(false);
    }
  };

  const active = view?.active ?? null;
  const seconds = useMemo(() => {
    void tick;
    if (!active) return 0;
    return active.segments.reduce((sum, segment) => {
      const start = new Date(segment.start).getTime();
      const end = segment.end ? new Date(segment.end).getTime() : Date.now();
      return sum + Math.max(0, (end - start) / 1000);
    }, 0);
  }, [active, tick]);

  const topProject = view?.by_project[0]?.minutes ?? 0;

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />
      <div className={cn(card, "flex flex-wrap items-center gap-4")}>
        <div className="min-w-56">
          <div className={kicker}>TIMER</div>
          <div className="mt-1 font-mono text-5xl tabular-nums">{duration(seconds)}</div>
          <div className="mt-1 text-sm text-muted-foreground">
            {active ? (
              <>
                <span className="font-semibold text-foreground">{active.project}</span>
                {active.status === "paused" ? " · paused" : " · running"}
                {active.note ? ` · ${active.note}` : ""}
              </>
            ) : (
              "No timer running."
            )}
          </div>
        </div>
        <div className="ml-auto flex flex-wrap items-end gap-2">
          <input
            value={project}
            onChange={(e) => setProject(e.target.value)}
            list="hours-projects"
            placeholder="Project"
            className={cn(field, "w-44")}
          />
          <datalist id="hours-projects">
            {(view?.projects ?? []).map((name) => (
              <option key={name} value={name} />
            ))}
          </datalist>
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Note (optional)"
            className={cn(field, "w-52")}
          />
          {!active && (
            <DeckButton
              disabled={busy || !project.trim()}
              onClick={() => void act({ action: "start", project, note }, "Timer started")}
              className={cn(pill, "bg-primary text-primary-foreground")}
            >
              Start
            </DeckButton>
          )}
          {active?.status === "running" && (
            <DeckButton
              disabled={busy}
              onClick={() => void act({ action: "pause" }, "Timer paused")}
              className={cn(pill, "border border-border bg-background")}
            >
              Pause
            </DeckButton>
          )}
          {active?.status === "paused" && (
            <DeckButton
              disabled={busy}
              onClick={() => void act({ action: "resume" }, "Timer resumed")}
              className={cn(pill, "bg-primary text-primary-foreground")}
            >
              Resume
            </DeckButton>
          )}
          {active && (
            <DeckButton
              disabled={busy}
              onClick={() => void act({ action: "stop" }, "Timer stopped")}
              className={cn(pill, "bg-destructive text-destructive-foreground")}
            >
              Stop
            </DeckButton>
          )}
          {active && (
            <DeckButton
              disabled={busy || !project.trim()}
              onClick={() =>
                void act({ action: "switch", project, note }, `Switched to ${project}`)
              }
              className={cn(pill, "border border-border bg-background")}
            >
              Switch
            </DeckButton>
          )}
        </div>
        <div className="flex w-full flex-wrap gap-8 border-t border-border pt-4">
          <div>
            <div className={kicker}>TODAY</div>
            <div className="mt-1 text-2xl font-semibold">
              {((view?.today_minutes ?? 0) / 60).toFixed(2)} h
            </div>
          </div>
          <div>
            <div className={kicker}>THIS WEEK</div>
            <div className="mt-1 text-2xl font-semibold">
              {((view?.week_minutes ?? 0) / 60).toFixed(2)} h
            </div>
          </div>
          <div>
            <div className={kicker}>PROJECTS</div>
            <div className="mt-1 text-2xl font-semibold">{view?.projects.length ?? 0}</div>
          </div>
        </div>
      </div>

      <div className="grid gap-4 @5xl:grid-cols-2">
        <div className={card}>
          <div className={kicker}>BY PROJECT · 14 DAYS</div>
          <div className="mt-3 space-y-2">
            {(view?.by_project ?? []).map((row) => (
              <div key={row.project}>
                <div className="flex justify-between text-xs">
                  <span className="truncate">{row.project}</span>
                  <span className="font-mono text-muted-foreground">
                    {(row.minutes / 60).toFixed(2)} h
                  </span>
                </div>
                <div className="mt-1 h-1.5 bg-border">
                  <div
                    className="h-full bg-primary"
                    style={{
                      width: `${topProject ? Math.max(3, (row.minutes / topProject) * 100) : 0}%`,
                    }}
                  />
                </div>
              </div>
            ))}
            {!view?.by_project.length && (
              <div className="text-xs text-muted-foreground">Start a timer to see totals.</div>
            )}
          </div>
        </div>
        <div className={card}>
          <div className={kicker}>RECENT ENTRIES</div>
          <div className="mt-3 max-h-72 space-y-1 overflow-y-auto pr-1">
            {(view?.entries ?? []).slice(0, 25).map((entry) => (
              <div
                key={entry.id}
                className="flex items-center gap-2 border-b border-border py-2 text-sm"
              >
                <span className="min-w-0 flex-1 truncate">
                  <span className="font-semibold">{entry.project}</span>
                  {entry.note ? (
                    <span className="text-muted-foreground"> · {entry.note}</span>
                  ) : null}
                </span>
                <span className="font-mono text-xs text-muted-foreground">
                  {entry.status === "running" || entry.status === "paused"
                    ? "active"
                    : `${(entry.minutes / 60).toFixed(2)} h`}
                </span>
                <DeckButton
                  onClick={() => void act({ action: "delete", id: entry.id }, "Entry deleted")}
                  className="font-mono text-[10px] text-muted-foreground hover:text-destructive"
                >
                  del
                </DeckButton>
              </div>
            ))}
            {!view?.entries.length && (
              <div className="text-xs text-muted-foreground">No time recorded yet.</div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- devices */

type Alarm = {
  id: string;
  label: string;
  time: string;
  days: number[];
  enabled: boolean;
  sound: string;
  note?: string;
  next_ring: string | null;
  seconds_until: number | null;
  snooze_until?: string | null;
};
type Device = {
  id: string;
  name: string;
  kind: string;
  last_seen: string;
  online: boolean;
  age_seconds: number | null;
};
type Notification = {
  id: string;
  title: string;
  body: string;
  level: string;
  at: string;
  read: boolean;
};
type DevicesView = {
  alarms: Alarm[];
  devices: Device[];
  notifications: Notification[];
  unread: number;
  rings: { id: string; label?: string; at: string; ack: boolean }[];
  server_time: string;
};

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const deviceId = () => {
  if (typeof window === "undefined") return "server";
  const existing = window.localStorage.getItem("command-centre-device-id");
  if (existing) return existing;
  const created = crypto.randomUUID();
  window.localStorage.setItem("command-centre-device-id", created);
  return created;
};

const countdown = (seconds: number | null) => {
  if (seconds == null) return "—";
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  if (seconds < 86400) return `${(seconds / 3600).toFixed(1)}h`;
  return `${Math.round(seconds / 86400)}d`;
};

export function DevicesView() {
  const [view, setView] = useState<DevicesView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    label: "",
    time: "07:00",
    days: [0, 1, 2, 3, 4] as number[],
    note: "",
  });

  const load = useCallback(async () => {
    try {
      setView(await call<DevicesView>("/api/devices"));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Device data is unavailable");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [load]);
  useEffect(() => {
    const beat = () =>
      void post("/api/devices/action", {
        op: "device.beat",
        id: deviceId(),
        name: navigator.userAgent.includes("iPad")
          ? "iPad"
          : navigator.userAgent.includes("iPhone")
            ? "iPhone"
            : "Browser",
        kind: "browser",
      }).catch(() => undefined);
    beat();
    const timer = setInterval(beat, 30000);
    return () => clearInterval(timer);
  }, []);

  const act = async (body: Record<string, unknown>, message?: string) => {
    setBusy(true);
    try {
      await post("/api/devices/action", body);
      if (message) toast.success(message);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Device action failed");
    } finally {
      setBusy(false);
    }
  };

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!form.label.trim()) return;
    await act({ op: "alarm.save", alarm: form }, "Alarm saved");
    setForm({ label: "", time: "07:00", days: [0, 1, 2, 3, 4], note: "" });
  };

  const toggleDay = (day: number) =>
    setForm({
      ...form,
      days: form.days.includes(day)
        ? form.days.filter((value) => value !== day)
        : [...form.days, day].sort(),
    });

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />
      <div className="grid gap-4 @5xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className={card}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className={kicker}>ALARMS</div>
              <div className="mt-1 text-sm text-muted-foreground">
                {view?.alarms.filter((alarm) => alarm.enabled).length ?? 0} enabled · rings every
                paired device
              </div>
            </div>
            <span className={cn(pill, "border border-border bg-background")}>
              {view?.unread ?? 0} unread
            </span>
          </div>
          <div className="mt-4 space-y-2">
            {(view?.alarms ?? []).map((alarm) => (
              <div
                key={alarm.id}
                className={cn(
                  "flex flex-wrap items-center gap-3 border p-3",
                  alarm.enabled
                    ? "border-border bg-background"
                    : "border-dashed border-border bg-background/40",
                )}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-lg tabular-nums">{alarm.time}</span>
                    <span className="truncate font-semibold">{alarm.label}</span>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                    {alarm.days.length === 7
                      ? "every day"
                      : alarm.days.map((day) => DAYS[day]).join(" ")}{" "}
                    · next in {countdown(alarm.seconds_until)}
                    {alarm.note ? ` · ${alarm.note}` : ""}
                  </div>
                </div>
                <DeckButton
                  disabled={busy}
                  onClick={() =>
                    void act(
                      { op: "alarm.toggle", id: alarm.id },
                      alarm.enabled ? "Alarm off" : "Alarm on",
                    )
                  }
                  className={cn(
                    pill,
                    alarm.enabled
                      ? "bg-primary text-primary-foreground"
                      : "border border-border bg-background",
                  )}
                >
                  {alarm.enabled ? "On" : "Off"}
                </DeckButton>
                <DeckButton
                  disabled={busy}
                  onClick={() =>
                    void act({ op: "alarm.snooze", id: alarm.id, minutes: 9 }, "Snoozed 9 minutes")
                  }
                  className={cn(pill, "border border-border bg-background")}
                >
                  Snooze
                </DeckButton>
                <DeckButton
                  disabled={busy}
                  onClick={() => void act({ op: "alarm.delete", id: alarm.id }, "Alarm removed")}
                  className="font-mono text-[10px] text-muted-foreground hover:text-destructive"
                >
                  del
                </DeckButton>
              </div>
            ))}
            {!view?.alarms.length && (
              <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                No alarms yet. Add one on the right.
              </div>
            )}
          </div>

          <div className="mt-6 border-t border-border pt-4">
            <div className={kicker}>NOTIFICATION CENTRE</div>
            <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
              <span>{view?.notifications.length ?? 0} recent</span>
              {(view?.unread ?? 0) > 0 && (
                <DeckButton
                  onClick={() => void act({ op: "notification.read_all" }, "All read")}
                  className="font-mono text-[10px] text-primary"
                >
                  mark all read
                </DeckButton>
              )}
            </div>
            <div className="mt-2 space-y-1">
              {(view?.notifications ?? []).slice(0, 10).map((item) => (
                <DeckButton
                  key={item.id}
                  onClick={() => !item.read && void act({ op: "notification.read", id: item.id })}
                  className={cn(
                    "flex w-full items-start gap-2 border-b border-border py-2 text-left text-sm",
                    item.read && "opacity-50",
                  )}
                >
                  <span
                    className={cn(
                      "mt-1.5 h-1.5 w-1.5 shrink-0",
                      item.read
                        ? "bg-border"
                        : item.level === "alarm"
                          ? "bg-destructive"
                          : "bg-primary",
                    )}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{item.title}</span>
                    {item.body && (
                      <span className="block truncate text-xs text-muted-foreground">
                        {item.body}
                      </span>
                    )}
                  </span>
                  <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                    {new Date(item.at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                </DeckButton>
              ))}
              {!view?.notifications.length && (
                <div className="text-xs text-muted-foreground">Nothing here yet.</div>
              )}
            </div>
          </div>
        </div>

        <div className="space-y-4">
          <form onSubmit={add} className={card}>
            <div className={kicker}>ADD ALARM</div>
            <div className="mt-3 space-y-2">
              <input
                value={form.label}
                onChange={(e) => setForm({ ...form, label: e.target.value })}
                placeholder="Label"
                className={field}
              />
              <input
                type="time"
                value={form.time}
                onChange={(e) => setForm({ ...form, time: e.target.value })}
                className={field}
              />
              <div className="flex flex-wrap gap-1">
                {DAYS.map((day, index) => (
                  <DeckButton
                    key={day}
                    type="button"
                    onClick={() => toggleDay(index)}
                    className={cn(
                      "h-9 w-10 border font-mono text-[10px]",
                      form.days.includes(index)
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-background text-muted-foreground",
                    )}
                  >
                    {day}
                  </DeckButton>
                ))}
              </div>
              <input
                value={form.note}
                onChange={(e) => setForm({ ...form, note: e.target.value })}
                placeholder="Note (optional)"
                className={field}
              />
              <DeckButton
                disabled={busy || !form.label.trim()}
                className={cn(pill, "w-full bg-primary text-primary-foreground")}
              >
                Save alarm
              </DeckButton>
            </div>
          </form>

          <div className={card}>
            <div className={kicker}>DEVICES</div>
            <div className="mt-2 space-y-1">
              {(view?.devices ?? []).map((device) => (
                <div key={device.id} className="flex items-center gap-2 text-sm">
                  <span className={cn("h-1.5 w-1.5", device.online ? "bg-primary" : "bg-border")} />
                  <span className="min-w-0 flex-1 truncate">{device.name}</span>
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {device.online
                      ? "online"
                      : device.age_seconds != null
                        ? `${Math.round(device.age_seconds / 60)}m ago`
                        : "never"}
                  </span>
                </div>
              ))}
              {!view?.devices.length && (
                <div className="text-xs text-muted-foreground">No device has checked in yet.</div>
              )}
            </div>
            <div className="mt-3 border-t border-border pt-2 font-mono text-[10px] text-muted-foreground">
              This browser checks in every 30 s.
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
