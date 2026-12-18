import * as React from "react"
import { motion, useReducedMotion } from "motion/react"
import { Link, NavLink, useLocation } from "react-router-dom"
import { LogOutIcon, MoonIcon, OrbitIcon, RefreshCwIcon, SunIcon } from "lucide-react"

import { Downloads } from "@/components/downloads"
import { PageTransition } from "@/components/motion/page-transition"
import { SPRING } from "@/components/motion/tokens"
import { useTheme } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useAuth } from "@/lib/auth"
import { GROUP_COLOR, NAV } from "@/lib/nav"
import { useRole } from "@/lib/role"
import { sceneLabel, useScenes } from "@/lib/scenes"

function ThemeToggle() {
  const { theme, setTheme } = useTheme()
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches)
  return (
    <Button variant="outline" size="icon" aria-label={dark ? "Light mode" : "Dark mode"} onClick={() => setTheme(dark ? "light" : "dark")}>
      {dark ? <SunIcon /> : <MoonIcon />}
    </Button>
  )
}

function Rail() {
  const reduce = useReducedMotion()
  const loc = useLocation()
  const { role } = useRole()
  const items = NAV.filter((n) => !("adminOnly" in n && n.adminOnly) || role === "admin")
  const groups = [...new Set(items.map((n) => n.group))]
  return (
    <aside className="flex w-[84px] shrink-0 flex-col items-center py-4 pl-4" aria-label="Main navigation">
      <Link to="/" aria-label="SPECTRA home" className="mb-4 flex size-12 items-center justify-center rounded-full bg-foreground text-background">
        <OrbitIcon className="size-5" strokeWidth={1.6} />
      </Link>
      <nav className="flex min-h-0 w-[60px] flex-1 flex-col items-center gap-1 overflow-y-auto rounded-full bg-card py-3 [scrollbar-width:none]">
        {groups.map((g, gi) => (
          <div key={g} className="flex flex-col items-center gap-1">
            {gi > 0 ? <span aria-hidden className="my-2 size-1.5 rounded-full" style={{ background: GROUP_COLOR[g] }} /> : null}
            {items.filter((n) => n.group === g).map((n) => {
              const active = "end" in n && n.end ? loc.pathname === n.to : loc.pathname.startsWith(n.to)
              return (
                <Tooltip key={n.id}>
                  <TooltipTrigger
                    render={
                      <NavLink
                        to={n.to}
                        aria-label={n.label}
                        aria-current={active ? "page" : undefined}
                        className={`relative flex size-11 items-center justify-center rounded-full outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-ring ${active ? "text-background" : "text-ink-3 hover:bg-(--soft) hover:text-foreground"}`}
                      />
                    }
                  >
                    {active ? <motion.span layoutId="rail-active" aria-hidden className="absolute inset-0 rounded-full bg-foreground" transition={reduce ? { duration: 0 } : SPRING} /> : null}
                    <n.icon className="relative size-[19px]" strokeWidth={1.6} />
                  </TooltipTrigger>
                  <TooltipContent side="right" sideOffset={12}>{n.label}</TooltipContent>
                </Tooltip>
              )
            })}
          </div>
        ))}
      </nav>
    </aside>
  )
}

function ServerStatus() {
  const { online } = useScenes()
  const label = online === null ? "Connecting to engine" : online ? "Engine running" : "Engine offline: run scripts\\start-spectra.ps1"
  const color = online === null ? "var(--nc-dot)" : online ? "var(--pass-dot)" : "var(--fail-dot)"
  return (
    <span className="flex h-10 items-center gap-2 rounded-full bg-card px-4 text-[13px] text-ink-2">
      <span className="size-2 rounded-full" style={{ background: color }} /> {label}
    </span>
  )
}

function UserMenu() {
  const { user, signOut } = useAuth()
  if (!user) return null
  return (
    <Button variant="outline" onClick={() => signOut()} title={`Signed in as ${user.email}`}>
      <LogOutIcon />{(user.user_metadata?.name as string) || user.email?.split("@")[0]}
    </Button>
  )
}

function TopBar() {
  const { scenes, sceneId, setSceneId, refresh } = useScenes()
  const loc = useLocation()
  // sessions and sectors pick their own dates; the global scene picker is for the evidence pages
  const showPicker = !["/", "/sources"].includes(loc.pathname) && !loc.pathname.startsWith("/sector") && !loc.pathname.startsWith("/session")
  return (
    <header className="sticky top-0 z-30 flex h-[76px] shrink-0 items-center gap-3 bg-background/85 px-(--space-content-x) backdrop-blur-md">
      <div className="flex flex-col">
        <span className="text-[17px] font-medium tracking-[-0.02em]">SPECTRA</span>
        <span className="text-[11.5px] text-ink-3">Orbital Planet Health Monitor · SDG-01</span>
      </div>
      <div className="ml-auto flex items-center gap-2">
        {showPicker ? (
          <>
            <NativeSelect aria-label="Scene" value={sceneId ?? ""} onChange={(e) => setSceneId(e.target.value)} className="w-[300px]">
              {scenes.length === 0 ? <NativeSelectOption value="">No scenes yet: open Satellite data</NativeSelectOption> : null}
              {scenes.map((s) => (
                <NativeSelectOption key={s.scene_id} value={s.scene_id}>{sceneLabel(s)} · {s.granule_id.slice(0, 26)}</NativeSelectOption>
              ))}
            </NativeSelect>
            <Button variant="outline" size="icon" aria-label="Refresh scenes" onClick={() => refresh()}><RefreshCwIcon /></Button>
          </>
        ) : null}
        <Downloads />
        <ServerStatus />
        <UserMenu />
        <ThemeToggle />
      </div>
    </header>
  )
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const loc = useLocation()
  return (
    <div className="flex h-screen w-full overflow-hidden bg-background text-foreground">
      <Rail />
      <div className="flex min-w-0 flex-1 flex-col">
        <main className="min-h-0 flex-1 overflow-y-auto">
          <TopBar />
          <div className="mx-auto flex max-w-[1680px] flex-col gap-(--space-section) px-(--space-content-x) pt-(--space-content-y) pb-12">
            <PageTransition routeKey={loc.pathname} className="flex flex-col gap-(--space-section)">{children}</PageTransition>
          </div>
        </main>
      </div>
    </div>
  )
}
