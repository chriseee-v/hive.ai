import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { pill } from "@/components/deck/parts";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const data = (await response.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!response.ok)
    throw new Error(data?.detail || data?.error || `Request failed (${response.status})`);
  return data as T;
}

const post = <T,>(path: string, body: unknown) =>
  call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

const card = "border border-border bg-card p-5";
const kicker = "font-mono text-[11px] tracking-widest text-muted-foreground";
const now = () => Date.now() / 1000;

function ErrorBar({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
      {message}
    </div>
  );
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

const uaLabel = (ua?: string | null) => {
  const value = String(ua ?? "");
  if (!value) return "Unknown device";
  const system = /iPhone/.test(value)
    ? "iPhone"
    : /iPad/.test(value)
      ? "iPad"
      : /Android/.test(value)
        ? /Mobile/.test(value)
          ? "Android phone"
          : "Android tablet"
        : /Windows/.test(value)
          ? "Windows"
          : /CrOS/.test(value)
            ? "Chromebook"
            : /Macintosh|Mac OS X/.test(value)
              ? "Mac"
              : /Linux/.test(value)
                ? "Linux"
                : "";
  const browser = /Edg(A|iOS)?\//.test(value)
    ? "Edge"
    : /OPR\/|Opera/.test(value)
      ? "Opera"
      : /SamsungBrowser/.test(value)
        ? "Samsung Internet"
        : /FxiOS|Firefox\//.test(value)
          ? "Firefox"
          : /HeadlessChrome/.test(value)
            ? "Headless Chrome"
            : /CriOS|Chrome\//.test(value)
              ? "Chrome"
              : /Version\/.*Safari\//.test(value)
                ? "Safari"
                : "";
  return system || browser
    ? [system, browser].filter(Boolean).join(" · ")
    : (value.split(/[\s/]/)[0] ?? value).slice(0, 30);
};

const isPhone = (ua?: string | null) => /iPhone|iPad|Android/.test(ua ?? "");
const hiddenIp = (ip?: string | null) => /^172\./.test(ip ?? "");
const showIp = (ip?: string | null) =>
  !ip ? "no address" : hiddenIp(ip) ? "IP hidden by the portal" : ip;

const ago = (stamp: number) => {
  const seconds = Math.max(0, Math.round(now() - stamp));
  if (seconds < 60) return "under a minute ago";
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} d ago`;
};

const when = (stamp: number) =>
  new Date(stamp * 1000).toLocaleString([], {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });

const istTime = (stamp: number) => {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(stamp * 1000));
  const pick = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${pick("day")} ${pick("month")} ${pick("hour")}:${pick("minute")}`;
};

/* ----------------------------------------------------------------- audit */

type Device = {
  id: string;
  ip: string;
  last_ip?: string | null;
  ua: string;
  created: number;
  last: number;
  you: boolean;
  views: number;
  vnc: number;
};

type AuditEvent = {
  ts: number;
  kind: string;
  ip: string;
  ua?: string;
  device?: string;
  mac?: string;
  code?: string;
  by?: string | null;
  was?: string;
  how?: string;
  n?: number;
};

type AuditPayload = {
  you: string;
  devices: Device[];
  log: AuditEvent[];
  top: { page: string; min: number }[];
  names: Record<string, string>;
};

type PairRequest = {
  request_id: string;
  code: string;
  device_name: string;
  ip: string;
  ua: string;
  ts: number;
  exp: number;
  device: string;
};

type UserAction = {
  id: string;
  category: string;
  action: string;
  user_email?: string;
  target?: string;
  outcome?: string;
  user_agent?: string;
  source?: string;
  created_at: string;
  detail?: Record<string, unknown>;
};

const AU_LOOK = new Set([
  "sign-in",
  "wrong-key",
  "new-address",
  "log-out",
  "log-out-all",
  "pair-approve",
  "pair-deny",
  "pair-wrong-code",
]);
const AU_SCRIPT =
  /curl|python|wget|HeadlessChrome|Playwright|node-fetch|undici|Go-http-client|okhttp|axios/i;

const groupEvents = (events: AuditEvent[]) => {
  const out: AuditEvent[] = [];
  const open = new Map<string, AuditEvent>();
  for (const event of events) {
    const key = [
      event.kind,
      event.ip,
      event.mac ?? "",
      event.device ?? "",
      event.ua ?? "",
      event.by ?? "",
    ].join("|");
    const group = open.get(key);
    if (group && group.ts - event.ts <= 86400) {
      group.n = (group.n ?? 1) + 1;
      continue;
    }
    const fresh = { ...event, n: 1 };
    out.push(fresh);
    open.set(key, fresh);
  }
  return out;
};

const eventText = (event: AuditEvent, devices: Device[], you: string) => {
  const deviceName = (id?: string) => {
    if (!id) return "a device";
    if (id === you) return "this device";
    const found = devices.find((item) => item.id === id);
    return found ? uaLabel(found.ua) : "a device";
  };
  switch (event.kind) {
    case "sign-in":
      return {
        head: "Signed in",
        detail: [
          uaLabel(event.ua),
          showIp(event.ip),
          event.how === "approved"
            ? "approved with a code"
            : event.how === "after log-out-all"
              ? "after Log out everything"
              : "",
        ],
        bad: false,
      };
    case "pair-approve":
    case "pair-deny":
      return {
        head: `${event.kind === "pair-approve" ? "Approved" : "Denied"} sign-in code ${String(event.code ?? "").slice(0, 3)} ${String(event.code ?? "").slice(3)}`,
        detail: [
          uaLabel(event.ua),
          showIp(event.ip),
          event.by === "audit-page" ? "from the Audit page" : "",
        ],
        bad: event.kind === "pair-deny",
      };
    case "pair-wrong-code":
      return { head: "Approval with a wrong code", detail: [showIp(event.ip)], bad: true };
    case "wrong-key":
      return { head: "Wrong key", detail: [uaLabel(event.ua), showIp(event.ip)], bad: true };
    case "new-address":
      return {
        head: "Same device, new address",
        detail: [`${showIp(event.was)} → ${showIp(event.ip)}`, deviceName(event.device)],
        bad: false,
      };
    case "log-out":
      return {
        head: `Logged out ${deviceName(event.device)}`,
        detail: [event.by ? `from ${deviceName(event.by)}` : ""],
        bad: false,
      };
    case "log-out-all":
      return {
        head: "Logged out every device",
        detail: [event.by ? `from ${deviceName(event.by)}` : ""],
        bad: false,
      };
    default:
      return { head: event.kind, detail: [showIp(event.ip)], bad: false };
  }
};

export function AuditView() {
  const [payload, setPayload] = useState<AuditPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pairs, setPairs] = useState<PairRequest[]>([]);
  const [showAllLog, setShowAllLog] = useState(false);
  const [busy, setBusy] = useState(false);
  const [newToken, setNewToken] = useState<string | null>(null);
  const [userActions, setUserActions] = useState<UserAction[]>([]);

  const load = useCallback(async () => {
    try {
      setPayload(await call<AuditPayload>("/api/audit/sessions"));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The audit page is unavailable");
    }
  }, []);

  const loadActions = useCallback(async () => {
    try {
      const data = await call<{ actions: UserAction[] }>("/api/activity/actions?limit=50");
      setUserActions(data.actions ?? []);
    } catch {
      // The action trail is optional while the page loads.
    }
  }, []);

  const loadPairs = useCallback(async () => {
    try {
      const data = await call<{ requests: PairRequest[] }>("/api/pair");
      setPairs(data.requests ?? []);
    } catch {
      // approval list is optional while the page loads
    }
  }, []);

  useEffect(() => {
    void load();
    void loadPairs();
    void loadActions();
    const audit = window.setInterval(() => void load(), 15000);
    const pair = window.setInterval(() => void loadPairs(), 8000);
    const actions = window.setInterval(() => void loadActions(), 10000);
    return () => {
      window.clearInterval(audit);
      window.clearInterval(pair);
      window.clearInterval(actions);
    };
  }, [load, loadPairs, loadActions]);

  const devices = payload?.devices ?? [];
  const you = payload?.you ?? "";
  const scripts = devices.filter((item) => AU_SCRIPT.test(item.ua) && item.id !== you);
  const people = devices.filter((item) => !AU_SCRIPT.test(item.ua) || item.id === you);
  const active = (item: Device) =>
    item.you || item.views > 0 || item.vnc > 0 || now() - item.last < 300;
  const online = people.filter(active).sort((a, b) => Number(b.you) - Number(a.you));
  const offline = people.filter((item) => !active(item));
  const livePairs = pairs.filter((item) => item.exp > now());

  const week = (payload?.log ?? []).filter(
    (event) => AU_LOOK.has(event.kind) && now() - event.ts < 7 * 86400,
  );
  const personEvents = week.filter(
    (event) => event.kind === "wrong-key" || !AU_SCRIPT.test(event.ua ?? ""),
  );
  const scriptEvents = week.filter(
    (event) => event.kind !== "wrong-key" && AU_SCRIPT.test(event.ua ?? ""),
  );
  const grouped = groupEvents(personEvents);
  const shown = showAllLog ? grouped : grouped.slice(0, 5);

  const decide = async (request: PairRequest, ok: boolean) => {
    setBusy(true);
    try {
      await post("/api/pair/decide", { code: request.code, ok });
      toast.success(ok ? `Approved ${request.device || uaLabel(request.ua)}` : "Sign-in denied");
      setPairs((current) => current.filter((item) => item.code !== request.code));
      await Promise.all([load(), loadPairs()]);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not answer the request");
    } finally {
      setBusy(false);
    }
  };

  const logout = async (device: Device) => {
    setBusy(true);
    try {
      const result = await post<{ n: number }>("/api/audit/logout", { id: device.id });
      toast.success(
        result.n ? `Logged out ${uaLabel(device.ua)}` : "That device was already logged out",
      );
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not log the device out");
    } finally {
      setBusy(false);
    }
  };

  const logoutAll = async () => {
    setBusy(true);
    try {
      const result = await post<{ token: string }>("/api/audit/logout-all", {});
      setNewToken(result.token);
      toast.success("Every other device is signed out; this one stays in");
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not log every device out");
    } finally {
      setBusy(false);
    }
  };

  const download = () => {
    window.open(`${API}/api/audit/export`, "_blank", "noopener");
  };

  const deviceRow = (device: Device, isActive: boolean) => {
    const ip = device.last_ip || device.ip;
    const label = payload?.names?.[ip] || payload?.names?.[device.ip];
    return (
      <div
        key={device.id}
        className={cn(
          "flex flex-wrap items-center gap-3 border border-border bg-background p-3",
          device.you && "border-primary/60",
        )}
      >
        <span className={cn("h-2 w-2", isActive ? "bg-primary" : "bg-border")} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
            <span className="truncate">
              {label ? `${label} · ${uaLabel(device.ua)}` : uaLabel(device.ua)}
            </span>
            {device.you && (
              <span className="border border-primary px-1.5 font-mono text-[9px] uppercase text-primary">
                this device
              </span>
            )}
            {device.views > 0 && (
              <span className="border border-border px-1.5 font-mono text-[9px] uppercase text-muted-foreground">
                {plural(device.views, "live view")}
              </span>
            )}
            {device.vnc > 0 && (
              <span className="border border-foreground/50 px-1.5 font-mono text-[9px] uppercase text-foreground">
                {plural(device.vnc, "screen")}
              </span>
            )}
          </div>
          <div className="mt-0.5 truncate font-mono text-[10px] text-muted-foreground">
            {showIp(ip)} · signed in {when(device.created)} · seen{" "}
            {device.you ? "now" : ago(device.last)}
          </div>
        </div>
        {isPhone(device.ua) ? (
          <span className="font-mono text-[10px] text-muted-foreground">phone</span>
        ) : (
          <span className="font-mono text-[10px] text-muted-foreground">laptop</span>
        )}
        {!device.you && (
          <DeckButton
            disabled={busy}
            onClick={() => void logout(device)}
            className="font-mono text-[10px] text-muted-foreground hover:text-destructive"
          >
            log out
          </DeckButton>
        )}
      </div>
    );
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />

      {livePairs.length > 0 && (
        <div className={card}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className={kicker}>SIGN-IN REQUESTS</div>
              <div className="mt-1 text-sm text-muted-foreground">
                Codes last 5 minutes. Approve the exact code the locked device shows.
              </div>
            </div>
            <span className="font-mono text-xs text-muted-foreground">{livePairs.length}</span>
          </div>
          <div className="mt-3 space-y-2">
            {livePairs.map((request) => {
              const left = Math.max(0, Math.ceil((request.exp - now()) / 60));
              return (
                <div
                  key={request.request_id}
                  className="flex flex-wrap items-center gap-3 border border-border bg-background p-3"
                >
                  <span className="font-mono text-lg tracking-[0.2em]">{`${request.code.slice(0, 3)} ${request.code.slice(3)}`}</span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-semibold">{uaLabel(request.ua)}</div>
                    <div className="truncate font-mono text-[10px] text-muted-foreground">
                      {showIp(request.ip)} · asked {ago(request.ts)} · {left} min left
                    </div>
                  </div>
                  <DeckButton
                    disabled={busy}
                    onClick={() => void decide(request, false)}
                    className={cn(pill, "border border-border bg-card")}
                  >
                    Deny
                  </DeckButton>
                  <DeckButton
                    disabled={busy}
                    onClick={() => void decide(request, true)}
                    className={cn(pill, "bg-primary text-primary-foreground")}
                  >
                    Approve
                  </DeckButton>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="grid gap-4 @7xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className={card}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className={kicker}>ACTIVE NOW</div>
              <div className="mt-1 text-sm text-muted-foreground">
                {devices.length
                  ? `${people.length} signed in · ${devices.length - people.length} scripts and tests`
                  : "No paired devices yet"}
              </div>
            </div>
            <DeckButton
              onClick={() => void load()}
              className={cn(pill, "border border-border bg-background")}
            >
              Refresh
            </DeckButton>
          </div>
          <div className="mt-3 space-y-2">
            {online.map((device) => deviceRow(device, true))}
            {!online.length && (
              <div className="border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
                No paired device has been seen in the last 5 minutes.
              </div>
            )}
          </div>

          {(offline.length > 0 || scripts.length > 0) && (
            <details className="mt-4">
              <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
                signed in, not active now · {offline.length + scripts.length}
              </summary>
              <div className="mt-2 space-y-2">
                {offline.map((device) => deviceRow(device, false))}
                {scripts.map((device) => deviceRow(device, false))}
              </div>
            </details>
          )}

          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-border pt-4">
            <span className="text-xs text-muted-foreground">
              {devices.filter((item) => !item.you).length
                ? `Log out the other ${plural(devices.filter((item) => !item.you).length, "device")}?`
                : "Log out every other device?"}
            </span>
            <DeckButton
              disabled={busy}
              onClick={() => void logoutAll()}
              className={cn(pill, "ml-auto border border-destructive/40 text-destructive")}
            >
              Log out everything
            </DeckButton>
          </div>

          {newToken && (
            <div className="mt-3 border border-border bg-background p-3 text-xs">
              <div className={kicker}>NEW PASS FOR THIS DEVICE</div>
              <code className="mt-1 block break-all font-mono text-[11px]">{newToken}</code>
              <div className="mt-2 flex gap-2">
                <DeckButton
                  onClick={() =>
                    void navigator.clipboard
                      ?.writeText(newToken)
                      .then(() => toast.success("Pass copied"))
                  }
                  className={cn(pill, "border border-border bg-card")}
                >
                  Copy
                </DeckButton>
                <DeckButton
                  onClick={() => setNewToken(null)}
                  className="font-mono text-[10px] text-muted-foreground"
                >
                  dismiss
                </DeckButton>
              </div>
            </div>
          )}
        </div>

        <div className={card}>
          <div className={kicker}>TIME PER PAGE · LAST 7 DAYS</div>
          <div className="mt-3 space-y-2">
            {(payload?.top ?? []).map((page) => (
              <div key={page.page} className="flex items-center gap-2">
                <span className="w-24 shrink-0 truncate text-sm">{page.page}</span>
                <span className="h-1.5 min-w-0 flex-1 bg-border">
                  <span
                    className="block h-full bg-primary"
                    style={{
                      width: `${Math.min(100, (page.min / Math.max(1, payload?.top?.[0]?.min ?? 1)) * 100)}%`,
                    }}
                  />
                </span>
                <span className="w-10 text-right font-mono text-[10px] text-muted-foreground">
                  {page.min}m
                </span>
              </div>
            ))}
            {!payload?.top?.length && (
              <div className="text-sm text-muted-foreground">No visits recorded yet.</div>
            )}
          </div>
        </div>
      </div>

      <div className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className={kicker}>USER / DEVICE ACTIONS</div>
            <div className="mt-1 text-sm text-muted-foreground">
              Sign-ins, agent builds, swarm control, tasks, tools and invites · no clicks · newest first
            </div>
          </div>
          <span className="font-mono text-xs text-muted-foreground">{userActions.length}</span>
        </div>
        <div className="mt-3 space-y-1">
          {userActions.slice(0, 10).map((item) => (
            <div
              key={item.id}
              className="flex flex-wrap items-center gap-3 border border-border bg-background p-2.5"
            >
              <span className="shrink-0 font-mono text-[10px] uppercase text-muted-foreground">
                {item.category}
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-semibold">
                  {item.action}
                  {item.target ? (
                    <span className="ml-2 font-mono text-[10px] font-normal text-muted-foreground">
                      {item.target}
                    </span>
                  ) : null}
                </div>
                <div className="mt-0.5 truncate font-mono text-[10px] text-muted-foreground">
                  {item.user_email || "local owner"} ·{" "}
                  {item.user_agent ? item.user_agent.slice(0, 50) : "unknown device"} ·{" "}
                  {item.outcome || "ok"}
                </div>
              </div>
              <time className="font-mono text-[10px] text-muted-foreground">
                {new Date(item.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
              </time>
            </div>
          ))}
          {!userActions.length && (
            <div className="border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              No user or device actions recorded yet.
            </div>
          )}
        </div>
      </div>

      <div className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className={kicker}>RECENT ACTIVITY</div>
            <div className="mt-1 text-sm text-muted-foreground">
              Sign-ins, wrong keys, new addresses and log-outs · last 7 days
            </div>
          </div>
          <DeckButton onClick={download} className={cn(pill, "border border-border bg-background")}>
            Download full log
          </DeckButton>
        </div>

        <div className="mt-3 space-y-1">
          {shown.map((event, index) => {
            const copy = eventText(event, devices, you);
            return (
              <div
                key={`${event.kind}-${event.ts}-${index}`}
                className={cn(
                  "flex flex-wrap items-center gap-3 border border-border bg-background p-2.5",
                  copy.bad && "border-destructive/40",
                )}
              >
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold">
                    {copy.head}
                    {event.n && event.n > 1 ? (
                      <span className="ml-2 font-mono text-[10px] text-muted-foreground">
                        {event.n} times
                      </span>
                    ) : null}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[10px] text-muted-foreground">
                    {copy.detail.filter(Boolean).join(" · ")}
                  </div>
                </div>
                <time
                  className="font-mono text-[10px] text-muted-foreground"
                  title={when(event.ts)}
                >
                  {ago(event.ts)}
                </time>
              </div>
            );
          })}
          {!shown.length && (
            <div className="border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              Nothing in the last 7 days.
            </div>
          )}
        </div>

        {grouped.length > 5 && (
          <DeckButton
            onClick={() => setShowAllLog((value) => !value)}
            className="mt-2 font-mono text-[10px] text-muted-foreground hover:text-foreground"
          >
            {showAllLog ? "Show fewer" : `Show all ${grouped.length}`}
          </DeckButton>
        )}

        {scriptEvents.length > 0 && (
          <details className="mt-3 border-t border-border pt-3">
            <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
              scripts and tests · {scriptEvents.length}
            </summary>
            <div className="mt-2 space-y-1">
              {groupEvents(scriptEvents).map((event, index) => {
                const copy = eventText(event, devices, you);
                return (
                  <div
                    key={`script-${event.ts}-${index}`}
                    className="flex flex-wrap items-center gap-3 border border-border bg-background p-2.5"
                  >
                    <span className="min-w-0 flex-1 truncate text-sm">{copy.head}</span>
                    <span className="font-mono text-[10px] text-muted-foreground">
                      {ago(event.ts)}
                    </span>
                  </div>
                );
              })}
            </div>
          </details>
        )}
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- changes */

type ChangeRow = {
  project: string;
  id: string;
  ts: string;
  t: number;
  what: string;
  backup?: string;
  result: string;
  check_url?: string;
  check_how?: string;
  origin?: string;
  machine?: string;
};

type ChangesPayload = {
  rows: ChangeRow[];
  projects: string[];
  total: number;
  older: number;
  days: number;
  rev: string;
};

const CH_RESULT: Record<string, { tone: string; label: string }> = {
  verified: { tone: "border-primary/60 bg-primary/10 text-primary", label: "Verified" },
  "rolled back": {
    tone: "border-foreground/50 bg-secondary/10 text-foreground",
    label: "Rolled back",
  },
  failed: { tone: "border-destructive/50 bg-destructive/10 text-destructive", label: "Failed" },
  "in progress": {
    tone: "border-border bg-background text-muted-foreground",
    label: "In progress",
  },
};

export function ChangesView() {

  const [form, setForm] = useState({ project: "hivedeck", id: "", what: "", result: "verified", machine: "", origin: "manual" });

  const submitChange = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!form.id.trim() || !form.what.trim()) return;
    try {
      await post("/api/changes/rows", {
        ...form,
        id: form.id.trim(),
        what: form.what.trim(),
        ts: new Date().toISOString(),
      });
      setForm((f) => ({ ...f, id: "", what: "" }));
      toast.success("Change recorded");
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not record change");
    }
  };
  const [payload, setPayload] = useState<ChangesPayload | null>(null);
  const [project, setProject] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setPayload(
        await call<ChangesPayload>(
          `/api/changes${project ? `?project=${encodeURIComponent(project)}` : ""}`,
        ),
      );
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The changes feed is unavailable");
    }
  }, [project]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 10000);
    return () => window.clearInterval(timer);
  }, [load]);

  const projects = useMemo(() => payload?.projects ?? [], [payload]);
  const active = project && !projects.includes(project) ? "" : project;
  const rows = payload?.rows ?? [];

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />
      <form onSubmit={submitChange} className={card}>
        <div className={kicker}>ADD A MANUAL CHANGE</div>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          <input value={form.project} onChange={(e) => setForm({ ...form, project: e.target.value })} placeholder="project" className="border border-border bg-background px-2 py-2 font-mono text-xs outline-none" />
          <input value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} placeholder="change id" className="border border-border bg-background px-2 py-2 font-mono text-xs outline-none" />
          <input value={form.what} onChange={(e) => setForm({ ...form, what: e.target.value })} placeholder="what changed" className="border border-border bg-background px-2 py-2 font-mono text-xs outline-none sm:col-span-2 lg:col-span-2" />
          <select value={form.result} onChange={(e) => setForm({ ...form, result: e.target.value })} className="border border-border bg-background px-2 py-2 font-mono text-xs outline-none">
            {["verified", "in progress", "rolled back", "failed"].map((r) => <option key={r}>{r}</option>)}
          </select>
          <input value={form.machine} onChange={(e) => setForm({ ...form, machine: e.target.value })} placeholder="machine (blank = auto-detect)" className="border border-border bg-background px-2 py-2 font-mono text-xs outline-none sm:col-span-2" />
          <button type="submit" className={cn(pill, "bg-primary text-primary-foreground")}>Add change</button>
        </div>
      </form>

      <div className={card}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className={kicker}>LIVE CHANGES</div>
            <div className="mt-1 text-sm text-muted-foreground">
              {payload
                ? payload.total
                  ? `${payload.total} changes in the last ${payload.days} days · newest first · India time`
                  : payload.older
                    ? `Nothing in the last ${payload.days} days`
                    : "Changes your chats make on live systems appear here."
                : "Loading…"}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {projects.length > 1 && (
              <>
                <DeckButton
                  onClick={() => setProject("")}
                  className={cn(
                    pill,
                    !active
                      ? "bg-foreground text-background"
                      : "border border-border bg-background",
                  )}
                >
                  All
                </DeckButton>
                {projects.map((name) => (
                  <DeckButton
                    key={name}
                    onClick={() => setProject(name)}
                    className={cn(
                      pill,
                      active === name
                        ? "bg-foreground text-background"
                        : "border border-border bg-background",
                    )}
                  >
                    {name}
                  </DeckButton>
                ))}
              </>
            )}
            <DeckButton
              onClick={() => void load()}
              className={cn(pill, "border border-border bg-background")}
            >
              Refresh
            </DeckButton>
          </div>
        </div>

        <div className="mt-4 space-y-2">
          {rows.map((row) => {
            const result = CH_RESULT[row.result] ?? {
              tone: "border-border bg-background",
              label: row.result,
            };
            return (
              <div
                key={`${row.project}-${row.id}`}
                className="border border-border bg-background p-3"
              >
                <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted-foreground">
                  <time dateTime={row.ts}>{istTime(row.t)}</time>
                  <span className="truncate text-foreground">{row.id}</span>
                  {row.machine && <span className="border border-border px-1.5">{row.machine}</span>}
                  {row.origin && <span className="text-muted-foreground">by {row.origin}</span>}
                  {projects.length > 1 && (
                    <span className="border border-border px-1.5 uppercase">{row.project}</span>
                  )}
                  <span
                    className={cn(
                      "ml-auto border px-2 py-0.5 font-mono text-[9px] uppercase",
                      result.tone,
                    )}
                  >
                    {result.label}
                  </span>
                </div>
                <p className="mt-2 text-sm">{row.what}</p>
                {row.backup && (
                  <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                    Backup <code>{row.backup}</code>
                  </p>
                )}
                {(row.check_url || row.check_how) && (
                  <p className="mt-1 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                    {row.check_url && (
                      <a
                        href={row.check_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="underline"
                      >
                        Check it yourself
                      </a>
                    )}
                    {row.check_how && <span>{row.check_how}</span>}
                  </p>
                )}
              </div>
            );
          })}
          {!rows.length && (
            <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              {payload?.older
                ? `No changes in the last ${payload.days} days.`
                : "No changes yet. When a chat changes a live system, it adds a row here."}
            </div>
          )}
        </div>

        {!!payload?.older && (
          <p className="mt-4 border-t border-border pt-3 text-xs text-muted-foreground">
            {payload.older} older {plural(payload.older, "change")} saved ·{" "}
            <a href={`${API}/api/changes/archive.json`} download className="underline">
              Download (JSON)
            </a>
          </p>
        )}
      </div>
    </section>
  );
}
