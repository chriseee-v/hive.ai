import { Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useHive } from "@/components/deck/hive-provider";
import type { Msg, Thread } from "@/lib/chat-data";
import { cn } from "@/lib/utils";

export function ChatOverview({
  title,
  threads,
  messages,
  connected,
  onLink,
  onNew,
  onDelete,
  compact,
}: {
  title: string;
  threads: Thread[];
  messages: Msg[];
  connected: boolean;
  onLink: () => void;
  onNew: () => void;
  onDelete: () => void;
  compact: boolean;
}) {
  const { s } = useHive();
  const days = Array.from({ length: 7 }, (_, index) => {
    const day = new Date();
    day.setHours(0, 0, 0, 0);
    day.setDate(day.getDate() - 6 + index);
    return {
      label: day.toLocaleDateString("en", { weekday: "narrow" }),
      count: messages.filter(
        (m) => m.role === "user" && new Date(m.created_at).toDateString() === day.toDateString(),
      ).length,
    };
  });
  const max = Math.max(1, ...days.map((day) => day.count));
  const action =
    "h-11 w-full rounded-none bg-card-2 font-mono text-[10px] uppercase text-muted-foreground shadow-none";
  return (
    <header data-chat-overview data-compact={compact} className={cn("transition-all duration-500 motion-reduce:transition-none", compact ? "mb-5" : "mb-8")}>
      <div>
      <h1 className={cn("w-full min-w-0 break-words font-mono uppercase leading-tight transition-[font-size] duration-500 motion-reduce:transition-none", compact ? "text-xl sm:text-2xl" : "text-3xl sm:text-5xl")}>
        {title}
      </h1>
      <div className={cn("flex flex-wrap items-center gap-2 transition-[margin] duration-500 motion-reduce:transition-none", compact ? "mt-2" : "mt-5 gap-4")}>
        <Button
          onClick={onLink}
          className="h-11 rounded-none bg-foreground px-5 text-background shadow-none hover:bg-foreground/90"
        >
          <Play fill="currentColor" />
          LINK AGENTS
        </Button>
        <Button
          onClick={onDelete}
          variant="ghost"
          className="h-11 rounded-none text-xs text-muted-foreground"
          disabled={!threads.length}
        >
          Delete thread
        </Button>
      </div>
      </div>
      <div className={cn("grid gap-3 transition-all duration-500 motion-reduce:transition-none", compact ? "mt-3 grid-cols-3" : "mt-8 grid-cols-1 sm:grid-cols-3")}>
        <section>
          <h2 className="mb-2 break-words font-mono text-[10px] uppercase text-muted-foreground">
            Weekly activity
          </h2>
          <div className={cn("border border-border transition-all duration-500 motion-reduce:transition-none", compact ? "p-2" : "p-3")}>
            <div className={cn("flex justify-center transition-all duration-500 motion-reduce:transition-none", compact ? "h-10 gap-1" : "mb-3 h-[64px] gap-2")}>
              {days.map((day, index) => (
                <div
                  key={index}
                  className="flex min-w-0 w-3 flex-col items-center gap-1"
                  title={`${day.count} messages`}
                >
                  <div className={cn("flex w-full flex-col justify-end bg-card-2 transition-all duration-500 motion-reduce:transition-none", compact ? "h-6" : "h-12")}>
                    <div
                      className="bg-primary"
                      style={{ height: `${Math.max(5, (day.count / max) * 100)}%` }}
                    />
                  </div>
                  <span className="font-mono text-[9px] text-muted-foreground">{day.label}</span>
                </div>
              ))}
            </div>
            <Button onClick={onNew} variant="secondary" className={cn(action, compact && "hidden")}>
              New conversation
            </Button>
          </div>
        </section>
        <section>
          <h2 className="mb-2 font-mono text-[10px] uppercase text-muted-foreground">Your stats</h2>
          <div className={cn("border border-border transition-all duration-500 motion-reduce:transition-none", compact ? "p-2" : "p-3")}>
            <div className={cn("grid grid-cols-2 gap-2 transition-all duration-500 motion-reduce:transition-none", compact ? "h-10" : "mb-3 h-[64px]")}>
              <div className="grid content-center justify-items-center bg-card-2">
                <span className={cn("font-mono", compact ? "text-sm" : "text-xl")}>{threads.length}</span>
                <span className="font-mono text-[9px] uppercase text-muted-foreground break-words text-center">
                  Threads
                </span>
              </div>
              <div className="grid content-center justify-items-center bg-card-2">
                <span className={cn("font-mono", compact ? "text-sm" : "text-xl")}>{connected ? "ON" : "OFF"}</span>
                <span className="font-mono text-[9px] uppercase text-muted-foreground break-words text-center">
                  Agent link
                </span>
              </div>
            </div>
            <Button onClick={onLink} variant="secondary" className={cn(action, compact && "hidden")}>
              Link settings
            </Button>
          </div>
        </section>
        <section>
          <h2 className="mb-2 font-mono text-[10px] uppercase text-muted-foreground">Top agents</h2>
          <div className={cn("border border-border transition-all duration-500 motion-reduce:transition-none", compact ? "p-2" : "p-3")}>
            <div className="grid grid-cols-3 gap-2">
              {s.agents.slice(0, 3).map((agent) => (
                <div key={agent.id} className="min-w-0 bg-card-2">
                  <img src={agent.avatar} alt={agent.name} title={agent.name} className={cn("w-full object-cover transition-all duration-500 motion-reduce:transition-none", compact ? "h-10" : "h-14")} />
                  <div className={cn("truncate py-1 text-center font-mono text-[9px] uppercase", compact && "hidden")}>
                    {agent.name}
                  </div>
                </div>
              ))}
            </div>
            <div className={cn("mt-3 flex h-11 items-center justify-center bg-card-2 font-mono text-[10px] uppercase text-muted-foreground", compact && "hidden")}>
              {s.agents.length} agents
            </div>
          </div>
        </section>
      </div>
    </header>
  );
}
