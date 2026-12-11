import { supabase } from "@/integrations/supabase/client";

export type PlaygroundMsg = { role: "user" | "assistant"; text: string; trace?: any[] };

const THREAD_KEY = "hivedeck.playground.thread";

async function userId(): Promise<string> {
  const { data } = await supabase.auth.getSession();
  return String(data?.session?.user?.id || "");
}

function threadKey(uid: string, agentId: string) {
  return `${THREAD_KEY}.${uid}.${agentId}`;
}

async function ensureThread(uid: string, agentId: string, title: string): Promise<string> {
  const saved = localStorage.getItem(threadKey(uid, agentId));
  if (saved) return saved;
  const id = crypto.randomUUID();
  const { error } = await supabase.from("chat_threads").insert({ id, user_id: uid, title: `Playground: ${title}` });
  if (error) throw error;
  localStorage.setItem(threadKey(uid, agentId), id);
  return id;
}

export async function loadPlaygroundChat(agentId: string, title: string): Promise<PlaygroundMsg[] | null> {
  const uid = await userId();
  if (!uid) return null;
  const tid = await ensureThread(uid, agentId, title);
  const { data, error } = await supabase.from("chat_messages").select("role,content,trace").eq("thread_id", tid).order("created_at", { ascending: true });
  if (error) throw error;
  return (data || []).map((m: any) => ({
    role: m.role === "assistant" ? "assistant" : "user",
    text: String(m.content || ""),
    ...(Array.isArray(m.trace) && m.trace.length ? { trace: m.trace } : {}),
  }));
}

export async function deletePlaygroundChat(agentId: string): Promise<void> {
  const uid = await userId();
  if (!uid) return;
  const tid = localStorage.getItem(threadKey(uid, agentId));
  if (tid) {
    await supabase.from("chat_messages").delete().eq("thread_id", tid);
    await supabase.from("chat_threads").delete().eq("id", tid);
    localStorage.removeItem(threadKey(uid, agentId));
  }
}


export async function savePlaygroundChat(agentId: string, title: string, messages: PlaygroundMsg[]): Promise<void> {
  const uid = await userId();
  if (!uid) return;
  const tid = await ensureThread(uid, agentId, title);
  await supabase.from("chat_messages").delete().eq("thread_id", tid);
  if (!messages.length) return;
  const rows = messages.map((m) => ({
    thread_id: tid,
    user_id: uid,
    role: m.role,
    content: m.text.slice(0, 20000),
    status: "completed",
    engine: "opencode",
    trace: (m.trace || []) as any,
  }));
  const { error } = await supabase.from("chat_messages").insert(rows as any);
  if (error) throw error;
}
