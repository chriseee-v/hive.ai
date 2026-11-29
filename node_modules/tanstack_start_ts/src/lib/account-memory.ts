import { createClient } from "@supabase/supabase-js";
import type { Database } from "../../../src/integrations/supabase/types";
import { supabase } from "@/integrations/supabase/client";

// The migration tooling generates the workspace's current schema at the root.
// This client shares the existing verified session, but never persists a second one.
async function memoryClient() {
  const { data, error } = await supabase.auth.getSession();
  if (error || !data.session || data.session.user.is_anonymous) throw new Error("Sign in to use account memory");
  const url = import.meta.env["VITE_SUPABASE_URL"];
  const key = import.meta.env["VITE_SUPABASE_PUBLISHABLE_KEY"] ?? import.meta.env["SUPABASE_PUBLISHABLE_KEY"];
  if (!url || !key) throw new Error("Account storage is not configured");
  const client = createClient<Database>(url, key, {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: { headers: { Authorization: `Bearer ${data.session.access_token}` } },
  });
  return { client, userId: data.session.user.id };
}

export async function listAccountMemories() {
  const { client, userId } = await memoryClient();
  const { data, error } = await client.from("account_memories").select("*").eq("user_id", userId).order("updated_at", { ascending: false });
  if (error) throw new Error(error.message);
  return data;
}

export async function saveAccountMemory(memory_key: string, content: string, source_thread_id: string | null) {
  if (!memory_key.trim() || !content.trim()) throw new Error("Enter a memory name and content");
  const { client, userId } = await memoryClient();
  const { error } = await client.from("account_memories").upsert({ user_id: userId, memory_key: memory_key.trim(), content: content.trim(), source_thread_id, enabled: true }, { onConflict: "user_id,memory_key" });
  if (error) throw new Error(error.message);
}

export async function forgetAccountMemory(id: string) {
  const { client, userId } = await memoryClient();
  const { error } = await client.from("account_memories").delete().eq("user_id", userId).eq("id", id);
  if (error) throw new Error(error.message);
}
