-- Bootstrap the hive.ai Supabase project (rduholsvsyvmwlnsqkrj)
-- Run once in the Supabase SQL editor. Safe to re-run.
-- Combines frontend/drizzle/migrations/0000_chat_profiles_threads.sql,
-- drizzle/migrations/0000_account_memories.sql and
-- supabase/migrations/0001_hivedeck_cloud.sql.

-- 1. Profiles + chat threads/messages ---------------------------------------
CREATE TABLE IF NOT EXISTS public.profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  display_name text,
  avatar_url text,
  agent_endpoint text,
  agent_token text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE ON public.profiles TO authenticated;
GRANT ALL ON public.profiles TO service_role;
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "own profile select" ON public.profiles;
CREATE POLICY "own profile select" ON public.profiles FOR SELECT TO authenticated USING (auth.uid() = id);
DROP POLICY IF EXISTS "own profile insert" ON public.profiles;
CREATE POLICY "own profile insert" ON public.profiles FOR INSERT TO authenticated WITH CHECK (auth.uid() = id);
DROP POLICY IF EXISTS "own profile update" ON public.profiles;
CREATE POLICY "own profile update" ON public.profiles FOR UPDATE TO authenticated USING (auth.uid() = id) WITH CHECK (auth.uid() = id);

CREATE OR REPLACE FUNCTION public.handle_new_user() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  INSERT INTO public.profiles (id, display_name, avatar_url)
  VALUES (NEW.id, COALESCE(NEW.raw_user_meta_data->>'full_name', NEW.raw_user_meta_data->>'name', split_part(NEW.email, '@', 1)), NEW.raw_user_meta_data->>'avatar_url')
  ON CONFLICT (id) DO NOTHING;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

CREATE TABLE IF NOT EXISTS public.chat_threads (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL DEFAULT auth.uid(),
  title text NOT NULL DEFAULT 'New conversation',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE, DELETE ON public.chat_threads TO authenticated;
GRANT ALL ON public.chat_threads TO service_role;
ALTER TABLE public.chat_threads ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "own threads" ON public.chat_threads;
CREATE POLICY "own threads" ON public.chat_threads FOR ALL TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE INDEX IF NOT EXISTS chat_threads_user_idx ON public.chat_threads(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS public.chat_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  thread_id uuid NOT NULL REFERENCES public.chat_threads(id) ON DELETE CASCADE,
  user_id uuid NOT NULL DEFAULT auth.uid(),
  role text NOT NULL,
  content text NOT NULL DEFAULT '',
  trace jsonb NOT NULL DEFAULT '[]'::jsonb,
  status text NOT NULL DEFAULT 'completed',
  engine text,
  created_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE, DELETE ON public.chat_messages TO authenticated;
GRANT ALL ON public.chat_messages TO service_role;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "own messages" ON public.chat_messages;
CREATE POLICY "own messages" ON public.chat_messages FOR ALL TO authenticated
  USING (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id AND EXISTS (SELECT 1 FROM public.chat_threads t WHERE t.id = thread_id AND t.user_id = auth.uid()));
CREATE INDEX IF NOT EXISTS chat_messages_thread_idx ON public.chat_messages(thread_id, created_at);

-- 2. Account memories -------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.account_memories (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL DEFAULT auth.uid(),
  memory_key text NOT NULL,
  content text NOT NULL,
  kind text NOT NULL DEFAULT 'preference',
  enabled boolean NOT NULL DEFAULT true,
  source_thread_id uuid REFERENCES public.chat_threads(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT account_memories_key UNIQUE(user_id,memory_key),
  CONSTRAINT account_memories_content_not_empty CHECK(length(trim(content)) > 0),
  CONSTRAINT account_memories_key_not_empty CHECK(length(trim(memory_key)) > 0)
);
GRANT SELECT, INSERT, UPDATE, DELETE ON public.account_memories TO authenticated;
GRANT ALL ON public.account_memories TO service_role;
ALTER TABLE public.account_memories ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS account_memories_owner ON public.account_memories;
CREATE POLICY account_memories_owner ON public.account_memories FOR ALL TO authenticated
  USING(user_id = auth.uid())
  WITH CHECK(user_id = auth.uid() AND (source_thread_id IS NULL OR EXISTS(SELECT 1 FROM public.chat_threads t WHERE t.id = account_memories.source_thread_id AND t.user_id = auth.uid())));
CREATE INDEX IF NOT EXISTS account_memories_lookup ON public.account_memories(user_id,enabled,updated_at DESC);
CREATE INDEX IF NOT EXISTS chat_messages_thread_order ON public.chat_messages(thread_id,created_at,id);
CREATE OR REPLACE FUNCTION public.touch_account_memory_updated_at() RETURNS trigger LANGUAGE plpgsql SET search_path = public AS $$ BEGIN NEW.updated_at = now(); RETURN NEW; END; $$;
DROP TRIGGER IF EXISTS account_memories_updated_at ON public.account_memories;
CREATE TRIGGER account_memories_updated_at BEFORE UPDATE ON public.account_memories FOR EACH ROW EXECUTE FUNCTION public.touch_account_memory_updated_at();

-- 3. Hivedeck invites + logs -------------------------------------------------
CREATE TABLE IF NOT EXISTS public.hivedeck_invites (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text UNIQUE NOT NULL,
  owner_id uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  machine_label text DEFAULT '',
  url text NOT NULL,
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS hivedeck_invites_code_idx ON public.hivedeck_invites (code);
CREATE INDEX IF NOT EXISTS hivedeck_invites_owner_idx ON public.hivedeck_invites (owner_id);

CREATE TABLE IF NOT EXISTS public.hivedeck_logs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ts timestamptz NOT NULL DEFAULT now(),
  source text NOT NULL DEFAULT 'backend',
  level text NOT NULL DEFAULT 'info',
  message text NOT NULL,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  user_id uuid REFERENCES auth.users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS hivedeck_logs_ts_idx ON public.hivedeck_logs (ts desc);
CREATE INDEX IF NOT EXISTS hivedeck_logs_level_idx ON public.hivedeck_logs (level);

ALTER TABLE public.hivedeck_invites ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hivedeck_logs ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "owners read own invites" ON public.hivedeck_invites;
CREATE POLICY "owners read own invites" ON public.hivedeck_invites FOR SELECT USING (auth.uid() = owner_id);
DROP POLICY IF EXISTS "owners read own logs" ON public.hivedeck_logs;
CREATE POLICY "owners read own logs" ON public.hivedeck_logs FOR SELECT USING (auth.uid() = user_id);
