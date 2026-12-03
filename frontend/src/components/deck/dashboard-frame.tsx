import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowUpRight, ChevronRight, Moon, Search, Sun, X, PanelsTopLeft, MessageSquare } from "lucide-react";
import { useWorkspace } from "@/components/deck/workspace-provider";
import { useTheme } from "@/components/deck/theme-provider";
import { Button } from "@/components/ui/button";
import { TABS, type Tab } from "@/components/deck/hive-provider";
import { BrandIcon, SECTION_META, TodayIcon } from "@/components/deck/navigation-data";
import { cn } from "@/lib/utils";
import { UserMenu } from "@/components/deck/user-menu";
import { VoiceControl } from "@/components/deck/voice-control";

export function DashboardFrame({ active, children, contained = false, actions }: {
  active: Tab | "Today"; children: ReactNode; contained?: boolean;
  actions?: { onDispatch: () => void; onStopAll: () => void };
}) {
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
  const workspace = useWorkspace();
  const current = active === "Today" ? "Hardware" : active;
  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [now, setNow] = useState<Date | null>(null);
  const tabs = useRef<HTMLElement>(null);
  useEffect(() => { tabs.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" }); }, [active]);
  useEffect(() => {
    const node = tabs.current;
    if (!node) return;
    const handleWheel = (event: WheelEvent) => {
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX) || node.scrollWidth <= node.clientWidth) return;
      event.preventDefault();
      node.scrollLeft += event.deltaY;
    };
    node.addEventListener("wheel", handleWheel, { passive: false });
    return () => node.removeEventListener("wheel", handleWheel);
  }, []);
  useEffect(() => { setNow(new Date()); const id = setInterval(() => setNow(new Date()), 30000); return () => clearInterval(id); }, []);
  const go = (tab: Tab, split = false) => { setSearchOpen(false); setQuery(""); workspace.dispatch({ type: "open", tab, current, split }); void navigate({ to: "/", search: { tab } }); };
  const hits = TABS.filter((tab) => `${tab} ${SECTION_META[tab].label} ${SECTION_META[tab].hint}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <div className={cn("bg-background text-foreground", contained ? "flex h-dvh min-h-0 overflow-hidden" : "min-h-dvh")}>
    <div className={cn("min-w-0 flex-1", contained && "flex min-h-0 flex-col")}>
      <header className="relative z-30 min-w-0 shrink-0 border-b border-border bg-background">
        <div className="flex min-h-[76px] items-center gap-3 px-4 lg:px-7">
          <Link to="/today" aria-label="Hivedeck Today" className="flex h-11 shrink-0 items-center gap-2"><BrandIcon className="h-5 w-5" /><span className="hidden font-mono text-xs sm:inline">HIVEDECK</span></Link>
          <div className="hidden shrink-0 items-center gap-2 font-mono text-[11px] text-muted-foreground lg:flex"><ChevronRight className="h-3 w-3" /><span className="text-foreground">{active === "Today" ? "TODAY" : SECTION_META[active].label.toUpperCase()}</span></div>
          <div className="relative min-w-0 flex-1 lg:ml-5 lg:max-w-lg">
            <form role="search" onSubmit={(event) => { event.preventDefault(); const first = hits[0]; if (first) go(first); }} className="flex h-11 items-center gap-2 rounded-md border border-border bg-card px-3 focus-within:border-foreground">
              <Search className="h-4 w-4 shrink-0 text-muted-foreground" />
              <input aria-label="Search dashboard" placeholder="Search dashboard…" value={query} onChange={(event) => { setQuery(event.target.value); setSearchOpen(true); }} onFocus={() => setSearchOpen(true)} onKeyDown={(event) => { if (event.key === "Escape") setSearchOpen(false); }} className="w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-muted-foreground" />
              {query && <Button variant="ghost" size="icon" type="button" className="h-7 w-7" aria-label="Clear search" onClick={() => setQuery("")}><X /></Button>}
            </form>
            {searchOpen && <>
              <div className="fixed inset-0 -z-10" onClick={() => setSearchOpen(false)} />
              <div className="absolute inset-x-0 top-13 max-h-80 overflow-y-auto rounded-md border border-border bg-popover p-2" aria-label="Search results">
                <p className="px-3 py-2 font-mono text-[10px] uppercase text-muted-foreground">Sections · {hits.length}</p>
                {hits.map((tab) => { const meta = SECTION_META[tab]; const Icon = meta.icon; return <Button key={tab} variant="ghost" onClick={() => go(tab)} className="h-12 w-full justify-start px-3 text-foreground"><Icon /><span className="min-w-0 truncate">{meta.label}</span><ArrowUpRight className="ml-auto text-muted-foreground" /></Button>; })}
                {!hits.length && <p className="px-3 py-5 text-sm text-muted-foreground">No matching sections.</p>}
              </div>
            </>}
          </div>
          <Button variant={active === "Chat" ? "default" : "outline"} className="h-11 shrink-0 px-3" title="Open Command Centre" aria-label="Open Command Centre" onClick={() => go("Chat", active !== "Today" && active !== "Chat")}><MessageSquare /><span className="hidden xl:inline">Command Centre</span></Button>
          <Button variant={workspace.state.enabled ? "default" : "outline"} size="icon" className="h-11 w-11 shrink-0" title={workspace.state.enabled ? "Exit multi-view" : "Open multi-view"} aria-label={workspace.state.enabled ? "Exit multi-view" : "Open multi-view"} aria-pressed={workspace.state.enabled} onClick={() => { workspace.dispatch({ type: "toggle", current }); if (active === "Today") void navigate({ to: "/", search: { tab: current } }); }}><PanelsTopLeft /></Button>
          <Button variant="outline" size="icon" className="h-11 w-11 shrink-0 rounded-md" title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} onClick={toggleTheme}>{theme === "dark" ? <Sun /> : <Moon />}</Button>
          <UserMenu />
          <span className="ml-auto hidden shrink-0 font-mono text-[11px] text-muted-foreground sm:block">{now?.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) ?? "--:--"}</span>
        </div>
        <nav ref={tabs} aria-label="Top tabs"
          className="no-scrollbar flex w-full min-w-0 snap-x gap-1 overflow-x-auto overscroll-x-contain overscroll-y-contain px-4 lg:px-7 [scrollbar-width:thin]">
          {["Today" as const, ...TABS.filter((tab) => tab !== "Chat")].map((tab) => { const Icon = tab === "Today" ? TodayIcon : SECTION_META[tab].icon; return <Button key={tab} asChild={tab === "Today"} variant="ghost" onClick={tab === "Today" ? undefined : () => go(tab)} aria-current={active === tab ? "page" : undefined} className={cn("h-12 shrink-0 snap-start rounded-none border-b-2 px-3 text-xs hover:bg-secondary hover:text-foreground", active === tab ? "border-foreground text-foreground" : "border-transparent text-muted-foreground")}>
            {tab === "Today" ? <Link to="/today"><Icon />Today</Link> : <><Icon />{SECTION_META[tab].label}{workspace.state.enabled && workspace.state.tabs.includes(tab) && <span className="h-1 w-1 shrink-0 bg-foreground" aria-label="Open in workspace" />}</>}
          </Button>; })}
        </nav>
      </header>
      <div className={cn("min-w-0", contained && "flex min-h-0 flex-1 flex-col overflow-hidden")}>{children}</div>
    </div>
    <VoiceControl active={active} />

  </div>;
}