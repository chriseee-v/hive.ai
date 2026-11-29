-- Hivedeck cloud tables (Supabase / Postgres)
-- Apply once in the Supabase SQL editor, or with:
--   psql "$SUPABASE_DB_URL" -f supabase/migrations/0001_hivedeck_cloud.sql

create table if not exists public.hivedeck_invites (
  id uuid primary key default gen_random_uuid(),
  code text unique not null,
  owner_id uuid references auth.users(id) on delete set null,
  machine_label text default '',
  url text not null,
  expires_at timestamptz not null,
  used_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists hivedeck_invites_code_idx on public.hivedeck_invites (code);
create index if not exists hivedeck_invites_owner_idx on public.hivedeck_invites (owner_id);

create table if not exists public.hivedeck_logs (
  id bigint generated always as identity primary key,
  ts timestamptz not null default now(),
  source text not null default 'backend',
  level text not null default 'info',
  message text not null,
  metadata jsonb not null default '{}'::jsonb,
  user_id uuid references auth.users(id) on delete set null
);

create index if not exists hivedeck_logs_ts_idx on public.hivedeck_logs (ts desc);
create index if not exists hivedeck_logs_level_idx on public.hivedeck_logs (level);

alter table public.hivedeck_invites enable row level security;
alter table public.hivedeck_logs enable row level security;

drop policy if exists "owners read own invites" on public.hivedeck_invites;
create policy "owners read own invites" on public.hivedeck_invites
  for select using (auth.uid() = owner_id);

drop policy if exists "owners read own logs" on public.hivedeck_logs;
create policy "owners read own logs" on public.hivedeck_logs
  for select using (auth.uid() = user_id);
