import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useState } from "react";
import { cn } from "@/lib/utils";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

type Launch = { supported: boolean; bridge?: string | null; reason?: string };
type LibraryGame = { name: string; title_id?: string | null; image?: string | null; source?: string };
type LibraryView = { games: LibraryGame[]; account?: string | null; cached?: boolean };
type LaunchResult = {
  launched: boolean;
  title: string;
  app?: string;
  error?: string;
  score?: number;
  title_id?: string;
  steps?: string[];
  screenshot_b64?: string;
  home_screenshot_b64?: string;
  menu_screenshot_b64?: string;
  choose_screenshot_b64?: string;
  closed?: boolean;
};
type LaunchResponse = { launched?: boolean; title?: string; result?: LaunchResult };

type Ps5State = {
  available: boolean;
  reachable: boolean;
  state: "awake" | "standby" | "unreachable" | "unknown";
  name?: string | null;
  host?: string | null;
  host_id?: string | null;
  system_version?: string | null;
  account_paired: boolean;
  credentials: number;
  error?: string | null;
  hint?: string | null;
  checked_at?: string;
  configured_host?: string | null;
  last_seen?: string | null;
  wake_timeout?: number;
  psn_token_saved?: boolean;
  launch: Launch;
};

type PairStart = {
  url: string;
  host?: string | null;
  name?: string | null;
  steps: string[];
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const data = (await response.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!response.ok) throw new Error(data?.detail || data?.error || `Request failed (${response.status})`);
  return data as T;
}

const post = <T,>(body: Record<string, unknown>) =>
  call<T>("/api/ps5/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

const stateLabel: Record<Ps5State["state"], string> = {
  awake: "Awake",
  standby: "Rest mode",
  unreachable: "Not reachable",
  unknown: "Unknown",
};

export function Ps5View() {
  const [state, setState] = useState<Ps5State | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [pairing, setPairing] = useState<PairStart | null>(null);
  const [redirect, setRedirect] = useState("");
  const [pin, setPin] = useState("");
  const [npsso, setNpsso] = useState("");
  const [psnOpen, setPsnOpen] = useState(false);
  const [hostDraft, setHostDraft] = useState("");
  const [passcode, setPasscode] = useState("");
  const [title, setTitle] = useState("");
  const [launchResult, setLaunchResult] = useState<LaunchResult | null>(null);
  const [library, setLibrary] = useState<LibraryView | null>(null);
  const [libraryError, setLibraryError] = useState<string | null>(null);
  const [libraryLoading, setLibraryLoading] = useState(false);
  const [libraryQuery, setLibraryQuery] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await call<Ps5State>("/api/ps5");
      setState(data);
      setHostDraft((current) => current || data.configured_host || data.host || "");
      setError(null);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not read the console state");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 15000);
    return () => clearInterval(timer);
  }, [load]);

  const act = async (op: string, body: Record<string, unknown> = {}) => {
    setBusy(op);
    setError(null);
    try {
      const data = await post<Ps5State>({ op, ...body });
      // Launch answers with the bridge result, not console state; reload instead.
      if (op === "launch") {
        await load();
        return null;
      }
      setState(data);
      return data;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "That console action failed");
      return null;
    } finally {
      setBusy(null);
    }
  };

  const startPairing = async () => {
    setBusy("pair.start");
    setError(null);
    try {
      const data = await call<PairStart>("/api/ps5/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ op: "pair.start" }),
      });
      setPairing(data);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not start pairing");
    } finally {
      setBusy(null);
    }
  };

  const pairWithPin = async () => {
    setBusy("pair.pin");
    setError(null);
    try {
      const data = await post<Ps5State>({ op: "pair.pin", pin: pin.trim(), npsso: npsso.trim() });
      setState(data);
      setPairing(null);
      setRedirect("");
      setPin("");
      setNpsso("");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Pairing failed");
    } finally {
      setBusy(null);
    }
  };

  const finishPairing = async () => {
    setBusy("pair.finish");
    setError(null);
    try {
      const data = await post<Ps5State>({ op: "pair.finish", redirect: redirect.trim(), pin: pin.trim() });
      setState(data);
      setPairing(null);
      setRedirect("");
      setPin("");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Pairing failed");
    } finally {
      setBusy(null);
    }
  };

  const loadLibrary = useCallback(async (refresh = false) => {
    setLibraryLoading(true);
    setLibraryError(null);
    try {
      const data = await call<LibraryView>(`/api/ps5/library${refresh ? "?refresh=true" : ""}`);
      setLibrary(data);
    } catch (exc) {
      setLibraryError(exc instanceof Error ? exc.message : "Could not load your PSN library");
    } finally {
      setLibraryLoading(false);
    }
  }, []);

  useEffect(() => {
    if (state?.psn_token_saved) void loadLibrary();
  }, [state?.psn_token_saved, loadLibrary]);

  const playLibraryGame = async (game: LibraryGame) => {
    setBusy("play_library_game");
    setError(null);
    setLaunchResult(null);
    try {
      const data = await post<LaunchResponse>({
        op: "play_library_game",
        title: game.name,
        image: game.image,
      });
      setLaunchResult(data.result ?? { launched: false, title: game.name });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : `Could not start ${game.name}`);
    } finally {
      setBusy(null);
    }
  };

  const openGame = async () => {
    const name = title.trim();
    if (!name) return;
    setBusy("launch");
    setError(null);
    setLaunchResult(null);
    try {
      const data = await post<LaunchResponse>({ op: "launch", title: name });
      setLaunchResult(data.result ?? { launched: Boolean(data.launched), title: name });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not open the game");
    } finally {
      setBusy(null);
    }
  };

  const saveToken = async () => {
    setBusy("psn.save");
    setError(null);
    try {
      await post<Ps5State>({ op: "psn.save", npsso: npsso.trim() });
      setNpsso("");
      await load();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not save the token");
    } finally {
      setBusy(null);
    }
  };

  const playSelected = async () => {
    setBusy("play_selected");
    setError(null);
    setLaunchResult(null);
    try {
      const data = await post<LaunchResponse>({ op: "play_selected" });
      setLaunchResult(data.result ?? { launched: Boolean(data.launched), title: "Selected game" });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not start the selected game");
    } finally {
      setBusy(null);
    }
  };

  const closeGame = async () => {
    setBusy("close_game");
    setError(null);
    setLaunchResult(null);
    try {
      const data = await post<LaunchResponse>({ op: "close_game" });
      setLaunchResult(data.result ?? { launched: false, title: "Close game" });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not close the game");
    } finally {
      setBusy(null);
    }
  };

  const awake = state?.state === "awake";
  const paired = Boolean(state?.account_paired);
  const powered = Boolean(state?.available && state?.reachable);
  const dot = !powered ? "bg-muted-foreground" : awake ? "bg-success" : "bg-primary";

  return (
    <section className="grid min-h-0 flex-1 gap-4 overflow-y-auto @5xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-4">
        {state && !state.available && (
          <div className="border border-foreground/40 bg-secondary/10 p-4 text-sm text-foreground">
            {state.error ?? "The PlayStation client is not installed on this host."}
            <div className="mt-1 font-mono text-[10px] text-foreground/80">
              Run .\install-ps5.ps1, then restart the backend.
            </div>
          </div>
        )}
        {error && (
          <div className="border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive">
            {error}
          </div>
        )}

        <div className="border border-border bg-card p-4">
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
            CONSOLE
          </div>
          <div className="mt-2 flex items-center gap-3">
            <span className={cn("h-2.5 w-2.5 shrink-0 rounded-full", dot)} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-lg font-semibold">
                {state?.name ?? "PlayStation 5"}
              </div>
              <div className="font-mono text-[11px] text-muted-foreground">
                {[state?.host, state?.system_version ? `fw ${state.system_version}` : null]
                  .filter(Boolean)
                  .join(" · ") || "—"}
              </div>
            </div>
            <span
              className={cn(
                "shrink-0 rounded-full border px-3 py-1 font-mono text-[10px] uppercase",
                awake
                  ? "border-success/50 text-success"
                  : powered
                    ? "border-primary text-primary"
                    : "border-border text-muted-foreground",
              )}
            >
              {state ? stateLabel[state.state] : "…"}
            </span>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <DeckButton
              type="button"
              disabled={busy !== null || !powered || awake || !paired}
              title={
                !paired
                  ? "Pair this PC with the console first"
                  : awake
                    ? "The console is already awake"
                    : undefined
              }
              onClick={() => void act("wake")}
              className="h-11 rounded-full bg-foreground px-5 font-mono text-[11px] uppercase text-background disabled:opacity-40"
            >
              {busy === "wake" ? "Waking…" : "Wake"}
            </DeckButton>
            <DeckButton
              type="button"
              disabled={busy !== null || !powered || !awake || !paired}
              title={
                !paired
                  ? "Pair this PC with the console first"
                  : !awake
                    ? "The console is already in rest mode"
                    : undefined
              }
              onClick={() => void act("standby", { passcode: passcode.trim() || undefined })}
              className="h-11 rounded-full border border-border px-5 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              {busy === "standby" ? "Sending…" : "Rest mode"}
            </DeckButton>
            <DeckButton
              type="button"
              disabled={busy !== null}
              onClick={() => void act("refresh", { force: true })}
              className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              Refresh
            </DeckButton>
            <span className="ml-auto font-mono text-[10px] text-muted-foreground">
              {state?.checked_at
                ? `checked ${new Date(state.checked_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`
                : "—"}
            </span>
          </div>
          {awake && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <label className="min-w-32 flex-1 font-mono text-[10px] uppercase text-muted-foreground">
                Console passcode (only if it has one)
                <input
                  value={passcode}
                  onChange={(event) => setPasscode(event.target.value.replace(/\D/g, "").slice(0, 4))}
                  inputMode="numeric"
                  placeholder="••••"
                  className="mt-1 h-11 w-full border border-border bg-background px-3 text-sm tracking-[0.4em] text-foreground outline-none focus:border-primary"
                />
              </label>
              <p className="w-full text-xs text-muted-foreground">
                Leave this blank unless you set a 4-digit login passcode on the console. A passcode that is
                not set will make Rest mode fail.
              </p>
            </div>
          )}
          {state?.hint && !error && (
            <div className="mt-3 font-mono text-[11px] text-muted-foreground">{state.hint}</div>
          )}
        </div>

        <div className="border border-border bg-card p-4">
          <div className="flex items-center justify-between">
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              REMOTE PLAY PAIRING
            </div>
            <span
              className={cn(
                "font-mono text-[10px] uppercase",
                paired ? "text-success" : "text-muted-foreground",
              )}
            >
              {paired ? "linked" : "not linked"}
            </span>
          </div>

          {!pairing && (
            <>
              <p className="mt-2 text-sm text-muted-foreground">
                Linking proves this PC to the console once. Wake the PS5, open{" "}
                <span className="text-foreground">Settings → System → Remote Play → Pair Device</span>,
                then type the 8-digit code the console shows. You will also need your PSN npsso token once so
                the console recognises the account — it never leaves this machine.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <DeckButton
                  type="button"
                  disabled={busy !== null || !powered || !awake}
                  title={!awake ? "The console must be awake to pair" : undefined}
                  onClick={() => void startPairing()}
                  className="h-11 rounded-full bg-primary px-4 font-mono text-[11px] uppercase text-primary-foreground disabled:opacity-40"
                >
                  {busy === "pair.start" ? "Opening…" : "Pair this PC"}
                </DeckButton>
                {paired && (
                  <DeckButton
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void act("pair.clear")}
                    className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase text-muted-foreground disabled:opacity-40"
                  >
                    Forget pairing
                  </DeckButton>
                )}
                {!awake && powered && (
                  <DeckButton
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void act("wake")}
                    className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
                  >
                    Wake it first
                  </DeckButton>
                )}
              </div>
            </>
          )}

          {pairing && (
            <div className="mt-2 space-y-3">
              <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
                {pairing.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
              <label className="block font-mono text-[10px] uppercase text-muted-foreground">
                Code shown on the PS5
                <input
                  value={pin}
                  onChange={(event) => setPin(event.target.value.replace(/\D/g, "").slice(0, 8))}
                  inputMode="numeric"
                  placeholder="••••••••"
                  className="mt-1 h-11 w-full border border-border bg-background px-3 text-sm tracking-[0.4em] text-foreground outline-none focus:border-primary"
                />
              </label>
              <label className="block font-mono text-[10px] uppercase text-muted-foreground">
                PSN npsso token{state?.psn_token_saved ? " — saved on this machine" : " (64 characters)"}
                <input
                  type="password"
                  value={npsso}
                  onChange={(event) => setNpsso(event.target.value)}
                  autoComplete="off"
                  placeholder={
                    state?.psn_token_saved
                      ? "Leave blank to reuse the saved token"
                      : "Sign in at playstation.com, then open ca.account.sony.com/api/v1/ssocookie"
                  }
                  className="mt-1 h-11 w-full border border-border bg-background px-3 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
              </label>
              <p className="text-xs text-muted-foreground">
                Use the account signed in on the PS5. A token you enter is saved in this host's local
                credential store for reuse; anyone with it can read your account, so do not paste it elsewhere.
              </p>
              <div className="flex flex-wrap gap-2">
                <DeckButton
                  type="button"
                  disabled={busy !== null || pin.trim().length < 6}
                  onClick={() => void pairWithPin()}
                  className="h-11 rounded-full bg-primary px-4 font-mono text-[11px] uppercase text-primary-foreground disabled:opacity-40"
                >
                  {busy === "pair.pin" ? "Pairing…" : "Pair device"}
                </DeckButton>
                <DeckButton
                  type="button"
                  disabled={busy !== null}
                  onClick={() => {
                    setPairing(null);
                    setRedirect("");
                    setPin("");
                    setNpsso("");
                  }}
                  className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
                >
                  Cancel
                </DeckButton>
                {state?.psn_token_saved && (
                  <DeckButton
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void act("pair.forget-token")}
                    className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase text-muted-foreground disabled:opacity-40"
                  >
                    Forget saved token
                  </DeckButton>
                )}
                {npsso.trim() && (
                  <DeckButton
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void saveToken()}
                    className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
                  >
                    {busy === "psn.save" ? "Saving…" : "Save token"}
                  </DeckButton>
                )}
              </div>

              <DeckButton
                type="button"
                onClick={() => setPsnOpen((open) => !open)}
                className="font-mono text-[10px] uppercase text-muted-foreground underline-offset-4 hover:underline"
              >
                {psnOpen ? "Hide" : "The console shows no code — sign in to PlayStation Network instead"}
              </DeckButton>

              {psnOpen && (
                <div className="space-y-3 border-l border-border pl-3">
                  <a
                    href={pairing.url}
                    target="_blank"
                    rel="noreferrer"
                    className="block border border-primary/40 p-2 text-center font-mono text-[10px] uppercase text-primary"
                  >
                    Open PlayStation Network sign-in
                  </a>
                  <p className="text-xs text-muted-foreground">
                    The code in the redirect URL is single-use and expires in about a minute. Sign in, copy
                    the address bar, and paste it straight away. Reopen the link for a fresh code.
                  </p>
                  <label className="block font-mono text-[10px] uppercase text-muted-foreground">
                    Redirect URL from the address bar
                    <input
                      value={redirect}
                      onChange={(event) => setRedirect(event.target.value)}
                      placeholder="https://remoteplay.dl.playstation.net/remoteplay/redirect?code=…"
                      className="mt-1 h-11 w-full border border-border bg-background px-3 font-mono text-xs text-foreground outline-none focus:border-primary"
                    />
                  </label>
                  <DeckButton
                    type="button"
                    disabled={busy !== null || !redirect.trim() || pin.trim().length < 6}
                    onClick={() => void finishPairing()}
                    className="h-11 rounded-full border border-primary px-4 font-mono text-[11px] uppercase text-primary disabled:opacity-40"
                  >
                    {busy === "pair.finish" ? "Linking…" : "Link with PSN sign-in"}
                  </DeckButton>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        <div className="border border-border bg-card p-4">
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
            GAMES AND APPS
          </div>
          {state?.launch?.supported ? (
            <>
              <p className="mt-2 text-sm text-muted-foreground">
                Launching is handled by the configured Remote Play bridge at{" "}
                <span className="font-mono text-[11px] text-foreground">{state.launch.bridge}</span>.
              </p>
              <form
                className="mt-3 flex flex-wrap gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  void openGame();
                }}
              >
                <input
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="Game or app name"
                  className="h-11 min-w-0 flex-1 border border-border bg-background px-3 text-sm outline-none focus:border-primary"
                />
                <DeckButton
                  type="submit"
                  disabled={busy !== null || !title.trim()}
                  className="h-11 rounded-full bg-primary px-4 font-mono text-[11px] uppercase text-primary-foreground disabled:opacity-40"
                >
                  {busy === "launch" ? "Launching…" : "Launch"}
                </DeckButton>
              </form>
              {launchResult && (
                <div className="mt-3 space-y-2">
                  <div className="text-sm text-muted-foreground">
                    {launchResult.closed !== undefined
                      ? launchResult.closed
                        ? "Game closed; back on the Home screen"
                        : "Menu sent — verify on the screen below that the game is closed"
                      : launchResult.launched
                        ? `Opened ${launchResult.app || launchResult.title}`
                        : launchResult.error || `Searched for ${launchResult.title} — verify on the screen below`}
                  </div>
                  {launchResult.steps && (
                    <div className="font-mono text-[10px] text-muted-foreground">
                      {launchResult.steps.join(" → ")}
                    </div>
                  )}
                  {launchResult.menu_screenshot_b64 && (
                    <img
                      src={`data:image/jpeg;base64,${launchResult.menu_screenshot_b64}`}
                      alt="Game context menu"
                      className="w-full border border-border"
                    />
                  )}
                  {launchResult.choose_screenshot_b64 && (
                    <img
                      src={`data:image/jpeg;base64,${launchResult.choose_screenshot_b64}`}
                      alt="Close Game highlighted"
                      className="w-full border border-border"
                    />
                  )}
                  {launchResult.home_screenshot_b64 && (
                    <img
                      src={`data:image/jpeg;base64,${launchResult.home_screenshot_b64}`}
                      alt="PlayStation screen before closing the game"
                      className="w-full border border-border"
                    />
                  )}
                  {launchResult.screenshot_b64 && (
                    <img
                      src={`data:image/jpeg;base64,${launchResult.screenshot_b64}`}
                      alt="PlayStation screen after launching"
                      className="w-full border border-border"
                    />
                  )}
                </div>
              )}
              <a
                href="http://127.0.0.1:8765"
                target="_blank"
                rel="noreferrer"
                className="mt-3 block border border-primary/40 p-2 text-center font-mono text-[10px] uppercase text-primary"
              >
                Open PS5 web remote (pick a game visually)
              </a>
              <DeckButton
                type="button"
                disabled={busy !== null}
                onClick={() => void playSelected()}
                className="mt-2 h-11 w-full rounded-full border border-border px-4 font-mono text-[11px] uppercase text-foreground disabled:opacity-40"
              >
                {busy === "play_selected" ? "Starting…" : "Press X on selected game"}
              </DeckButton>
              <p className="text-xs text-muted-foreground">
                Select a game tile in the web remote or with the controller first, then press this button.
              </p>
              <DeckButton
                type="button"
                disabled={busy !== null}
                onClick={() => void closeGame()}
                className="mt-2 h-11 w-full rounded-full border border-border px-4 font-mono text-[11px] uppercase text-foreground disabled:opacity-40"
              >
                {busy === "close_game" ? "Closing…" : "Close current game (Home → Options → Close Game)"}
              </DeckButton>
            </>
          ) : (
            <div className="mt-2 space-y-2 text-sm text-muted-foreground">
              <p>{state?.launch?.reason ?? "Launching is not wired up on this host."}</p>
              <p className="font-mono text-[10px] leading-relaxed">
                Power and status work without a stream. Starting a title needs the console's video
                and controller channel, which is a separate Remote Play client build.
              </p>
            </div>
          )}
        </div>

        <div className="border border-border bg-card p-4">
          <div className="flex items-center justify-between">
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              YOUR PSN LIBRARY
            </div>
            <DeckButton
              type="button"
              disabled={libraryLoading || busy !== null}
              onClick={() => void loadLibrary(true)}
              className="font-mono text-[10px] uppercase text-muted-foreground hover:text-foreground disabled:opacity-40"
            >
              {libraryLoading ? "Loading…" : "Refresh"}
            </DeckButton>
          </div>
          {!state?.psn_token_saved ? (
            <div className="mt-2 space-y-2 text-sm text-muted-foreground">
              <p>
                Your console pairing proves this PC to the PS5. The library comes from Sony's website API,
                which needs a browser sign-in cookie (npsso). Save it once in the pairing panel above:
              </p>
              <div className="flex flex-wrap gap-2">
                <a
                  href="https://www.playstation.com/en-us/login/"
                  target="_blank"
                  rel="noreferrer"
                  className="border border-primary/40 px-3 py-1 font-mono text-[10px] uppercase text-primary"
                >
                  1. Sign in at playstation.com
                </a>
                <a
                  href="https://ca.account.sony.com/api/v1/ssocookie"
                  target="_blank"
                  rel="noreferrer"
                  className="border border-primary/40 px-3 py-1 font-mono text-[10px] uppercase text-primary"
                >
                  2. Open the npsso page
                </a>
              </div>
              <p className="text-xs">
                Copy the 64-character <span className="font-mono">npsso</span> value, paste it into the token
                field above, and press Save token. Then this panel fills in automatically.
              </p>
            </div>
          ) : libraryError ? (
            <p className="mt-2 text-sm text-destructive">{libraryError}</p>
          ) : (
            <>
              <input
                value={libraryQuery}
                onChange={(event) => setLibraryQuery(event.target.value)}
                placeholder="Filter games…"
                className="mt-3 h-10 w-full border border-border bg-background px-3 text-sm outline-none focus:border-primary"
              />
              <div className="mt-3 grid max-h-96 grid-cols-2 gap-2 overflow-y-auto @xl:grid-cols-3">
                {(library?.games ?? [])
                  .filter((game) => game.name.toLowerCase().includes(libraryQuery.trim().toLowerCase()))
                  .map((game) => (
                    <DeckButton
                      key={game.title_id || game.name}
                      type="button"
                      disabled={busy !== null}
                      onClick={() => void playLibraryGame(game)}
                      className="group flex flex-col overflow-hidden border border-border bg-background text-left disabled:opacity-40"
                    >
                      {game.image ? (
                        <img
                          src={game.image}
                          alt=""
                          className="h-28 w-full object-cover group-hover:opacity-80"
                        />
                      ) : (
                        <div className="flex h-28 w-full items-center justify-center font-mono text-[10px] text-muted-foreground">
                          no cover
                        </div>
                      )}
                      <span className="line-clamp-2 px-2 py-1 text-xs text-foreground">{game.name}</span>
                    </DeckButton>
                  ))}
              </div>
              {library && !library.games.length && (
                <p className="mt-2 text-sm text-muted-foreground">No games found on this account.</p>
              )}
            </>
          )}
        </div>

        <div className="border border-border bg-card p-4">
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
            THIS HOST
          </div>
          <div className="mt-2 space-y-1 font-mono text-[11px] text-muted-foreground">
            <div>client {state?.available ? "installed" : "missing"}</div>
            <div>console id {state?.host_id ?? "—"}</div>
            <div>credentials {state?.credentials ?? 0}</div>
            <div>wake timeout {state?.wake_timeout ? `${Math.round(state.wake_timeout)}s` : "—"}</div>
            <div>last seen {state?.last_seen ? new Date(state.last_seen).toLocaleString() : "—"}</div>
          </div>
          <form
            className="mt-3 flex flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void act("config", { host: hostDraft.trim() });
            }}
          >
            <input
              value={hostDraft}
              onChange={(event) => setHostDraft(event.target.value)}
              placeholder="Console IP or hostname"
              className="h-11 min-w-0 flex-1 border border-border bg-background px-3 font-mono text-xs outline-none focus:border-primary"
            />
            <DeckButton
              type="submit"
              disabled={busy !== null || !hostDraft.trim()}
              className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              Set address
            </DeckButton>
          </form>
          <p className="mt-2 font-mono text-[10px] text-muted-foreground">
            Blank uses a LAN discovery search. Credentials stay in .run/admin on this PC and are
            never sent to the dashboard.
          </p>
        </div>
      </div>
    </section>
  );
}
