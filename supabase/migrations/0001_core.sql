-- SPECTRA core schema: scenes, investigations, agent runs, evidence, reports
create extension if not exists vector;
create extension if not exists postgis;

create table if not exists public.scenes (
  id text primary key,
  product text not null,
  instrument text not null,
  granule_id text not null,
  acquired timestamptz,
  footprint geometry(Polygon, 4326),
  bands int,
  units text,
  layers text[] default '{}',
  provenance jsonb default '{}'::jsonb,
  created_at timestamptz default now()
);
create index if not exists scenes_footprint_idx on public.scenes using gist (footprint);

create table if not exists public.investigations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete cascade,
  task text not null,
  mission text check (mission in ('agriculture','water','methane','multi')),
  region geometry(Geometry, 4326),
  date_start date,
  date_end date,
  status text not null default 'queued'
    check (status in ('queued','planning','awaiting_approval','running','completed','failed','cancelled')),
  plan jsonb,
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

create table if not exists public.agent_steps (
  id bigserial primary key,
  investigation_id uuid references public.investigations(id) on delete cascade,
  node text not null,
  status text not null check (status in ('started','completed','failed','skipped')),
  input jsonb,
  output jsonb,
  error text,
  duration_ms int,
  created_at timestamptz default now()
);
create index if not exists agent_steps_inv_idx on public.agent_steps (investigation_id, id);

-- deterministic science outputs, kept separate from LLM prose
create table if not exists public.analysis_results (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid references public.investigations(id) on delete cascade,
  scene_id text references public.scenes(id),
  engine text not null,
  algorithm text not null,
  algorithm_version text not null,
  metrics jsonb not null,
  geometry geometry(Geometry, 4326),
  confidence real,
  validation_status text default 'unvalidated',
  created_at timestamptz default now()
);

create table if not exists public.evidence_items (
  id uuid primary key default gen_random_uuid(),
  result_id uuid references public.analysis_results(id) on delete cascade,
  kind text not null check (kind in ('pixel_spectrum','confounder_check','reference_match','temporal_delta','layer')),
  location geometry(Point, 4326),
  payload jsonb not null,
  created_at timestamptz default now()
);

create table if not exists public.reports (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid references public.investigations(id) on delete cascade,
  district text,
  severity text,
  facts jsonb not null,        -- numbers copied from analysis_results
  narrative text,              -- LLM-written explanation of facts
  model text,
  created_at timestamptz default now()
);

create table if not exists public.reference_knowledge (
  id bigserial primary key,
  title text not null,
  source_url text,
  content text not null,
  embedding vector(1024)
);

alter table public.scenes enable row level security;
alter table public.investigations enable row level security;
alter table public.agent_steps enable row level security;
alter table public.analysis_results enable row level security;
alter table public.evidence_items enable row level security;
alter table public.reports enable row level security;
alter table public.reference_knowledge enable row level security;

create policy "scenes readable" on public.scenes for select to authenticated using (true);
create policy "refs readable" on public.reference_knowledge for select to authenticated using (true);
create policy "own investigations" on public.investigations for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own steps" on public.agent_steps for select to authenticated
  using (exists (select 1 from public.investigations i where i.id = investigation_id and i.user_id = (select auth.uid())));
create policy "own results" on public.analysis_results for select to authenticated
  using (exists (select 1 from public.investigations i where i.id = investigation_id and i.user_id = (select auth.uid())));
create policy "own evidence" on public.evidence_items for select to authenticated
  using (exists (select 1 from public.analysis_results r join public.investigations i on i.id = r.investigation_id
                 where r.id = result_id and i.user_id = (select auth.uid())));
create policy "own reports" on public.reports for select to authenticated
  using (exists (select 1 from public.investigations i where i.id = investigation_id and i.user_id = (select auth.uid())));
