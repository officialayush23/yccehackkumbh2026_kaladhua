-- who the person is in each sector: role (persona), goal, area; seeds every session in that sector
create table if not exists public.sector_profiles (
  user_id uuid not null references auth.users(id) on delete cascade,
  sector text not null check (sector in ('crops','water','methane')),
  persona text not null,
  goal text,
  area jsonb not null default '{"name":"Nagpur"}'::jsonb,
  updated_at timestamptz not null default now(),
  primary key (user_id, sector)
);
alter table public.sector_profiles enable row level security;
create policy "own sector profiles" on public.sector_profiles for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);

-- sessions belong to a person and a sector; the engine fills context and messages
alter table public.chat_sessions add column if not exists user_id uuid references auth.users(id) on delete cascade;
alter table public.chat_sessions add column if not exists sector text check (sector in ('crops','water','methane'));
alter table public.chat_sessions add column if not exists persona text;
alter table public.chat_sessions add column if not exists goal text;
alter table public.chat_sessions add column if not exists state jsonb not null default '{}'::jsonb;
create index if not exists chat_sessions_user_idx on public.chat_sessions(user_id, sector, updated_at desc);
create policy "own sessions" on public.chat_sessions for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "own session messages" on public.chat_messages for select to authenticated
  using (exists (select 1 from public.chat_sessions s where s.id = session_id and s.user_id = (select auth.uid())));

-- background tasks (investigations) can belong to a session
alter table public.investigations add column if not exists session_id uuid references public.chat_sessions(id) on delete set null;
create index if not exists investigations_session_idx on public.investigations(session_id);
