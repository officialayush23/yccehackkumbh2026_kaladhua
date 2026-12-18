-- analyst chat sessions and messages (the engine writes over a direct Postgres connection)
create table if not exists public.chat_sessions (
  id uuid primary key,
  title text,
  context jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists public.chat_messages (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.chat_sessions(id) on delete cascade,
  role text not null check (role in ('user','agent')),
  text text not null,
  intent text,
  router text,
  cards jsonb,
  actions jsonb,
  ms real,
  created_at timestamptz not null default now()
);
create index if not exists chat_messages_session_idx on public.chat_messages(session_id, id);
create index if not exists chat_sessions_updated_idx on public.chat_sessions(updated_at desc);
alter table public.chat_sessions enable row level security;
alter table public.chat_messages enable row level security;
