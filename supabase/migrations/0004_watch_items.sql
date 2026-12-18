-- things a person asked SPECTRA to track: an area, a field, a lake or an emission site,
-- with its outline (PostGIS) and what to monitor there. Owned by the person, linked to a session.
create table if not exists public.watch_items (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  session_id uuid references public.chat_sessions(id) on delete set null,
  sector text not null check (sector in ('crops','water','methane')),
  kind text not null check (kind in ('area','field','lake','site')),
  name text not null,
  geom geometry(Geometry, 4326) not null,
  bbox jsonb not null,
  monitor text[] not null default '{}',
  source text not null default 'drawn' check (source in ('drawn','search','location','picked','agent')),
  area_id text,
  created_at timestamptz not null default now()
);
create index if not exists watch_items_user_idx on public.watch_items(user_id, sector, created_at desc);
create index if not exists watch_items_geom_idx on public.watch_items using gist (geom);
alter table public.watch_items enable row level security;
create policy "own watch items" on public.watch_items for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
