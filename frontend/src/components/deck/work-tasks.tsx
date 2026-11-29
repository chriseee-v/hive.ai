import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { pill } from "@/components/deck/parts";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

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

const field =
  "h-11 w-full border border-border bg-background px-3 text-sm outline-none focus:border-primary";
const card = "border border-border bg-card p-5";
const kicker = "font-mono text-[11px] tracking-widest text-muted-foreground";

const STATUSES = ["todo", "doing", "waiting", "done"] as const;
const PRIORITIES = ["high", "normal", "low"] as const;
type Status = (typeof STATUSES)[number];
type Priority = (typeof PRIORITIES)[number];

type Task = {
  id: string;
  title: string;
  project?: string | null;
  project_name?: string | null;
  status: Status;
  priority: Priority;
  due?: string | null;
  today?: string | null;
  waiting_on: string;
  link: string;
  ref: string;
  note: string;
  source: string;
  created_at: string;
  updated_at: string;
  done_at?: string | null;
  prev_status?: string | null;
};

type Project = {
  id: string;
  name: string;
  root: string;
  client: string;
  color: string;
  active: number;
  created_at: string;
};
type Snapshot = { rev: number; updated: string; projects: Project[]; tasks: Task[] };

const localDay = (offset = 0) => {
  const day = new Date();
  day.setDate(day.getDate() + offset);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
};

const statusTone: Record<Status, string> = {
  doing: "bg-primary text-primary-foreground",
  todo: "border border-border bg-background",
  waiting: "border border-foreground/50 bg-secondary/10 text-foreground",
  done: "border border-border bg-background text-muted-foreground line-through",
};

const dayLabel = (value?: string | null) => {
  if (!value) return "";
  if (value === localDay()) return "today";
  if (value === localDay(1)) return "tomorrow";
  return value;
};

const emptyDraft = () => ({
  title: "",
  project: "",
  priority: "normal" as Priority,
  due: "",
  today: false,
  waiting_on: "",
  link: "",
  ref: "",
  note: "",
});

export function WorkTasks() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [scope, setScope] = useState<"open" | "today" | "done" | "all">("open");
  const [projectFilter, setProjectFilter] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState(emptyDraft());
  const [adding, setAdding] = useState(false);
  const [tokenOpen, setTokenOpen] = useState(false);
  const [token, setToken] = useState<{ token: string; file: string; fingerprint: string } | null>(
    null,
  );
  const [tokenError, setTokenError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [taskData, projectData] = await Promise.all([
        call<{ tasks: Task[] }>("/api/work/tasks"),
        call<{ projects: Project[] }>("/api/work/projects"),
      ]);
      setSnapshot({
        rev: 0,
        updated: new Date().toISOString(),
        tasks: taskData.tasks,
        projects: projectData.projects,
      });
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Work tasks are unavailable");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 10000);
    return () => clearInterval(timer);
  }, [load]);

  const tasks = snapshot?.tasks ?? [];
  const projects = snapshot?.projects ?? [];

  const selectedTask = tasks.find((task) => task.id === selected) ?? null;

  useEffect(() => {
    if (!selectedTask) return;
    setDraft({
      title: selectedTask.title,
      project: selectedTask.project ?? "",
      priority: selectedTask.priority,
      due: selectedTask.due ?? "",
      today: selectedTask.today === localDay(),
      waiting_on: selectedTask.waiting_on,
      link: selectedTask.link,
      ref: selectedTask.ref,
      note: selectedTask.note,
    });
  }, [selectedTask?.id, selectedTask?.updated_at]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return tasks
      .filter((task) => {
        if (scope === "open" && task.status === "done") return false;
        if (scope === "done" && task.status !== "done") return false;
        if (scope === "today" && task.today !== localDay() && task.status !== "done") return false;
        if (projectFilter && task.project !== projectFilter) return false;
        if (!needle) return true;
        return [task.title, task.note, task.ref, task.waiting_on, task.project_name]
          .filter(Boolean)
          .some((value) => String(value).toLowerCase().includes(needle));
      })
      .sort((a, b) => {
        const rank: Record<Status, number> = { doing: 0, todo: 1, waiting: 2, done: 3 };
        if (scope === "today") return Number(a.status === "done") - Number(b.status === "done");
        return rank[a.status] - rank[b.status] || a.title.localeCompare(b.title);
      });
  }, [tasks, scope, projectFilter, query]);

  const counts = useMemo(
    () => ({
      open: tasks.filter((task) => task.status !== "done").length,
      today: tasks.filter((task) => task.today === localDay() && task.status !== "done").length,
      done: tasks.filter((task) => task.status === "done").length,
      high: tasks.filter((task) => task.status !== "done" && task.priority === "high").length,
      waiting: tasks.filter((task) => task.status === "waiting").length,
    }),
    [tasks],
  );

  const refresh = async (op: string, payload: Record<string, unknown>, message: string) => {
    setBusy(true);
    try {
      const data = await post<Snapshot>("/api/work/tasks/action", { op, ...payload });
      setSnapshot(data);
      setError(null);
      if (message) toast.success(message);
      return data;
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save the task");
      return null;
    } finally {
      setBusy(false);
    }
  };

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft.title.trim()) return;
    const data = await refresh(
      "task.save",
      {
        task: {
          title: draft.title,
          project: draft.project || "",
          priority: draft.priority,
          due: draft.due || "",
          today: draft.today ? "today" : "",
          waiting_on: draft.waiting_on,
          ref: draft.ref,
          note: draft.note,
        },
      },
      "Task added",
    );
    if (data) {
      setDraft(emptyDraft());
      setAdding(false);
    }
  };

  const saveSelected = async () => {
    if (!selectedTask) return;
    await refresh(
      "task.save",
      {
        task: {
          id: selectedTask.id,
          title: draft.title,
          project: draft.project || "",
          priority: draft.priority,
          due: draft.due || "",
          today: draft.today ? "today" : "",
          waiting_on: draft.waiting_on,
          link: draft.link,
          ref: draft.ref,
          note: draft.note,
        },
      },
      "Task saved",
    );
  };

  const setStatus = async (task: Task, status: Status) => {
    await refresh(
      "task.save",
      { task: { id: task.id, status } },
      status === "done" ? "Task done" : `Moved to ${status}`,
    );
  };

  const plan = async (task: Task, value: string) => {
    const data = await refresh(
      "task.save",
      { task: { id: task.id, today: value } },
      value ? "Planned for today" : "Taken off today",
    );
    if (data) setDraft((current) => ({ ...current, today: Boolean(value) }));
  };

  const remove = async (task: Task) => {
    await refresh("task.delete", { id: task.id }, "Task deleted");
    if (selected === task.id) setSelected(null);
  };

  const showToken = async () => {
    setTokenOpen(true);
    setTokenError(null);
    try {
      setToken(
        await call<{ token: string; file: string; fingerprint: string }>("/api/work/api-token"),
      );
    } catch (e) {
      setToken(null);
      setTokenError(
        e instanceof Error ? e.message : "The token is not available from this browser",
      );
    }
  };

  const rotate = async () => {
    setBusy(true);
    try {
      setToken(
        await post<{ token: string; file: string; fingerprint: string }>(
          "/api/work/api-token/rotate",
          {},
        ),
      );
      toast.success("Work API token rotated");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not rotate the token");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-4">
      {error && (
        <div className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className={card}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className={kicker}>TASKS</div>
            <div className="mt-1 text-sm text-muted-foreground">
              {counts.open} open · {counts.today} planned today · {counts.high} high priority ·{" "}
              {counts.waiting} waiting
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <DeckButton
              onClick={() => void showToken()}
              className={cn(pill, "border border-border bg-background")}
            >
              API token
            </DeckButton>
            <DeckButton
              onClick={() => setAdding((value) => !value)}
              className={cn(pill, "bg-primary text-primary-foreground")}
            >
              {adding ? "Close" : "+ New task"}
            </DeckButton>
          </div>
        </div>

        {tokenOpen && (
          <div className="mt-4 border border-border bg-background p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className={kicker}>TOKEN-SCOPED /api/v1</span>
              <DeckButton
                onClick={() => setTokenOpen(false)}
                className="ml-auto font-mono text-[10px] text-muted-foreground"
              >
                close
              </DeckButton>
            </div>
            {tokenError && <div className="mt-2 text-destructive">{tokenError}</div>}
            {token && (
              <>
                <code className="mt-2 block break-all font-mono text-xs">{token.token}</code>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <DeckButton
                    onClick={() =>
                      void navigator.clipboard
                        ?.writeText(token.token)
                        .then(() => toast.success("Token copied"))
                    }
                    className={cn(pill, "border border-border bg-card")}
                  >
                    Copy
                  </DeckButton>
                  <DeckButton
                    onClick={() => void rotate()}
                    disabled={busy}
                    className={cn(pill, "border border-border bg-card")}
                  >
                    Rotate
                  </DeckButton>
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {token.fingerprint} · {token.file}
                  </span>
                </div>
                <div className="mt-2 text-xs text-muted-foreground">
                  <code>tools\work</code> reads this file automatically. Chats use{" "}
                  <code>Authorization: Bearer …</code> against <code>/api/v1/tasks</code>.
                </div>
              </>
            )}
          </div>
        )}

        {adding && (
          <form onSubmit={add} className="mt-4 border border-border bg-background p-4">
            <div className="grid gap-2 @3xl:grid-cols-2">
              <input
                autoFocus
                value={draft.title}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                placeholder="Task title"
                className={field}
              />
              <select
                value={draft.project}
                onChange={(e) => setDraft({ ...draft, project: e.target.value })}
                className={field}
              >
                <option value="">No project</option>
                {projects
                  .filter((project) => project.active)
                  .map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))}
              </select>
            </div>
            <div className="mt-2 grid gap-2 @xl:grid-cols-2 @5xl:grid-cols-4">
              <select
                value={draft.priority}
                onChange={(e) => setDraft({ ...draft, priority: e.target.value as Priority })}
                className={field}
              >
                {PRIORITIES.map((priority) => (
                  <option key={priority} value={priority}>
                    {priority} priority
                  </option>
                ))}
              </select>
              <input
                type="date"
                value={draft.due}
                onChange={(e) => setDraft({ ...draft, due: e.target.value })}
                className={field}
              />
              <input
                value={draft.waiting_on}
                onChange={(e) => setDraft({ ...draft, waiting_on: e.target.value })}
                placeholder="Waiting on (optional)"
                className={field}
              />
              <label className="flex h-11 items-center gap-2 border border-border bg-background px-3 text-sm">
                <input
                  type="checkbox"
                  checked={draft.today}
                  onChange={(e) => setDraft({ ...draft, today: e.target.checked })}
                />
                Plan for today
              </label>
            </div>
            <div className="mt-2 flex gap-2">
              <input
                value={draft.ref}
                onChange={(e) => setDraft({ ...draft, ref: e.target.value })}
                placeholder="Reference (e.g. ADO 5959)"
                className={field}
              />
              <DeckButton
                disabled={busy || !draft.title.trim()}
                className={cn(pill, "shrink-0 bg-primary text-primary-foreground")}
              >
                Add task
              </DeckButton>
            </div>
          </form>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-2">
          {(["open", "today", "done", "all"] as const).map((value) => (
            <DeckButton
              key={value}
              onClick={() => setScope(value)}
              className={cn(
                pill,
                scope === value
                  ? "bg-foreground text-background"
                  : "border border-border bg-background",
              )}
            >
              {value}
              {value === "open"
                ? ` · ${counts.open}`
                : value === "today"
                  ? ` · ${counts.today}`
                  : value === "done"
                    ? ` · ${counts.done}`
                    : ""}
            </DeckButton>
          ))}
          <select
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            className="ml-auto h-9 border border-border bg-background px-2 text-xs"
          >
            <option value="">All projects</option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search"
            className="h-9 w-40 border border-border bg-background px-2 text-xs outline-none focus:border-primary"
          />
        </div>

        <div className="mt-3 grid gap-4 @5xl:grid-cols-[minmax(0,1fr)_21rem]">
          <div className="space-y-1">
            {visible.map((task) => (
              <div
                key={task.id}
                className={cn(
                  "flex flex-wrap items-center gap-2 border p-2.5",
                  selected === task.id
                    ? "border-primary bg-primary/5"
                    : "border-border bg-background",
                )}
              >
                <input
                  type="checkbox"
                  checked={task.status === "done"}
                  onChange={() => void setStatus(task, task.status === "done" ? "todo" : "done")}
                  disabled={busy}
                  title="Mark done"
                />
                <DeckButton
                  onClick={() => setSelected(task.id === selected ? null : task.id)}
                  className="min-w-0 flex-1 text-left"
                >
                  <span
                    className={cn(
                      "block truncate text-sm",
                      task.status === "done"
                        ? "text-muted-foreground line-through"
                        : task.priority === "high"
                          ? "font-semibold"
                          : "",
                    )}
                  >
                    {task.title}
                  </span>
                  <span className="mt-0.5 block truncate font-mono text-[10px] text-muted-foreground">
                    {task.project_name ?? "no project"}
                    {task.due ? ` · due ${dayLabel(task.due)}` : ""}
                    {task.waiting_on ? ` · waiting on ${task.waiting_on}` : ""}
                    {task.today ? ` · ${dayLabel(task.today)}` : ""}
                    {task.ref ? ` · ${task.ref}` : ""}
                  </span>
                </DeckButton>
                <span className={cn("font-mono text-[9px] uppercase", statusTone[task.status])}>
                  {task.status}
                </span>
                <select
                  value={task.status}
                  onChange={(e) => void setStatus(task, e.target.value as Status)}
                  disabled={busy}
                  className="h-7 border border-border bg-background px-1 font-mono text-[10px]"
                >
                  {STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {status}
                    </option>
                  ))}
                </select>
              </div>
            ))}
            {!visible.length && (
              <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                {tasks.length
                  ? "Nothing matches this filter."
                  : "No tasks yet. Add the first one with + New task."}
              </div>
            )}
          </div>

          <div className="border border-border bg-background p-3">
            {!selectedTask ? (
              <div className="grid h-40 place-items-center text-center text-xs text-muted-foreground">
                Select a task to edit it, or add a new one.
              </div>
            ) : (
              <>
                <div className="flex items-center gap-2">
                  <span className={kicker}>TASK</span>
                  <span className="ml-auto font-mono text-[10px] text-muted-foreground">
                    {selectedTask.id}
                  </span>
                </div>
                <div className="mt-2 space-y-1.5">
                  <input
                    value={draft.title}
                    onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                    className={field}
                  />
                  <div className="flex gap-1.5">
                    <select
                      value={draft.project}
                      onChange={(e) => setDraft({ ...draft, project: e.target.value })}
                      className={cn(field, "min-w-0 flex-1")}
                    >
                      <option value="">No project</option>
                      {projects.map((project) => (
                        <option key={project.id} value={project.id}>
                          {project.name}
                        </option>
                      ))}
                    </select>
                    <select
                      value={draft.priority}
                      onChange={(e) => setDraft({ ...draft, priority: e.target.value as Priority })}
                      className={cn(field, "w-24")}
                    >
                      {PRIORITIES.map((priority) => (
                        <option key={priority} value={priority}>
                          {priority}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex gap-1.5">
                    <input
                      type="date"
                      value={draft.due}
                      onChange={(e) => setDraft({ ...draft, due: e.target.value })}
                      className={field}
                    />
                    <label className="flex h-11 shrink-0 items-center gap-1.5 border border-border bg-card px-2 text-xs">
                      <input
                        type="checkbox"
                        checked={draft.today}
                        onChange={(e) => setDraft({ ...draft, today: e.target.checked })}
                      />
                      today
                    </label>
                  </div>
                  <input
                    value={draft.waiting_on}
                    onChange={(e) => setDraft({ ...draft, waiting_on: e.target.value })}
                    placeholder="Waiting on"
                    className={field}
                  />
                  <div className="flex gap-1.5">
                    <input
                      value={draft.ref}
                      onChange={(e) => setDraft({ ...draft, ref: e.target.value })}
                      placeholder="Reference"
                      className={field}
                    />
                    <input
                      value={draft.link}
                      onChange={(e) => setDraft({ ...draft, link: e.target.value })}
                      placeholder="Link"
                      className={field}
                    />
                  </div>
                  <textarea
                    value={draft.note}
                    onChange={(e) => setDraft({ ...draft, note: e.target.value })}
                    rows={5}
                    placeholder="Notes"
                    className="w-full border border-border bg-card p-2 text-sm outline-none focus:border-primary"
                  />
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <DeckButton
                    onClick={() => void saveSelected()}
                    disabled={busy || !draft.title.trim()}
                    className={cn(pill, "bg-primary text-primary-foreground")}
                  >
                    Save
                  </DeckButton>
                  <DeckButton
                    onClick={() => void plan(selectedTask, draft.today ? "" : localDay())}
                    disabled={busy}
                    className={cn(pill, "border border-border bg-card")}
                  >
                    {draft.today ? "Remove from today" : "Plan today"}
                  </DeckButton>
                  <DeckButton
                    onClick={() =>
                      void setStatus(selectedTask, selectedTask.status === "done" ? "todo" : "done")
                    }
                    disabled={busy}
                    className={cn(pill, "border border-border bg-card")}
                  >
                    {selectedTask.status === "done" ? "Reopen" : "Mark done"}
                  </DeckButton>
                  <DeckButton
                    onClick={() => void remove(selectedTask)}
                    disabled={busy}
                    className={cn(pill, "ml-auto border border-destructive/40 text-destructive")}
                  >
                    Delete
                  </DeckButton>
                </div>
                <div className="mt-2 font-mono text-[10px] text-muted-foreground">
                  {selectedTask.source ? `source ${selectedTask.source} · ` : ""}
                  {selectedTask.updated_at
                    ? `updated ${new Date(selectedTask.updated_at).toLocaleString()}`
                    : ""}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
