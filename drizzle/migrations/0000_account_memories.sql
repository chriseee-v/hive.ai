CREATE TABLE public.account_memories (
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
CREATE POLICY account_memories_owner ON public.account_memories FOR ALL TO authenticated USING(user_id = auth.uid()) WITH CHECK(user_id = auth.uid() AND (source_thread_id IS NULL OR EXISTS(SELECT 1 FROM public.chat_threads t WHERE t.id = account_memories.source_thread_id AND t.user_id = auth.uid())));
CREATE INDEX account_memories_lookup ON public.account_memories(user_id,enabled,updated_at DESC);
CREATE INDEX IF NOT EXISTS chat_messages_thread_order ON public.chat_messages(thread_id,created_at,id);
CREATE FUNCTION public.touch_account_memory_updated_at() RETURNS trigger LANGUAGE plpgsql SET search_path = public AS $$ BEGIN NEW.updated_at = now(); RETURN NEW; END; $$;
CREATE TRIGGER account_memories_updated_at BEFORE UPDATE ON public.account_memories FOR EACH ROW EXECUTE FUNCTION public.touch_account_memory_updated_at();