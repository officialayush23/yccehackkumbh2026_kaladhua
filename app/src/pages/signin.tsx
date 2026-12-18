import * as React from "react"
import { OrbitIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { supabase } from "@/lib/supabase"
import { SECTOR_LIST } from "@/lib/sectors"
import { DemoProfiles } from "@/components/demo-profiles"

export function SignInPage() {
  const [mode, setMode] = React.useState<"in" | "up">("in")
  const [email, setEmail] = React.useState("")
  const [password, setPassword] = React.useState("")
  const [name, setName] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [msg, setMsg] = React.useState<{ kind: "error" | "info"; text: string }>()

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setMsg(undefined)
    try {
      if (mode === "in") {
        const { error } = await supabase.auth.signInWithPassword({ email, password })
        if (error) throw error
      } else {
        const { data, error } = await supabase.auth.signUp({ email, password, options: { data: { name } } })
        if (error) throw error
        if (!data.session) setMsg({ kind: "info", text: "Account created. Open the confirmation email we sent, then sign in here." })
      }
    } catch (err: any) {
      const t = String(err?.message ?? err)
      setMsg({ kind: "error", text: /Invalid login/i.test(t) ? "Wrong email or password." : /not confirmed/i.test(t) ? "Please confirm your email first (check your inbox), then sign in." : t })
    } finally { setBusy(false) }
  }

  return (
    <div className="grid min-h-screen grid-cols-1 bg-background lg:grid-cols-[1.1fr_1fr]">
      <section className="flex flex-col justify-between bg-foreground p-12 text-background">
        <div className="flex items-center gap-3">
          <span className="flex size-11 items-center justify-center rounded-full bg-background text-foreground"><OrbitIcon className="size-5" /></span>
          <span className="text-[19px] font-semibold">SPECTRA</span>
        </div>
        <div className="flex max-w-[520px] flex-col gap-5">
          <h1 className="text-[40px] leading-[1.1] font-light">Answers from the light satellites see, for the people who act on them.</h1>
          <p className="text-[15px] leading-relaxed opacity-75">Tell SPECTRA who you are and what you need. It reads ESA Sentinel-2 and NASA EMIT data for your area and answers in plain words, with the maps and spectra as proof.</p>
          <div className="flex flex-col gap-2.5 pt-2">
            {SECTOR_LIST.map((s) => (
              <div key={s.id} className="flex items-center gap-3 text-[14px]">
                <span className="flex size-8 items-center justify-center rounded-full" style={{ background: s.bg, color: s.color }}><s.icon className="size-4" /></span>
                <span><b className="font-semibold">{s.label}</b> <span className="opacity-70">· {s.tagline}</span></span>
              </div>
            ))}
          </div>
        </div>
        <span className="text-[12px] opacity-50">HackKumbh 2026 · SDG-01 Orbital Planet Health Monitor</span>
      </section>
      <section className="flex flex-col items-center justify-center gap-6 p-10">
        <form onSubmit={submit} className="flex w-full max-w-[380px] flex-col gap-4">
          <h2 className="text-[24px] font-semibold">{mode === "in" ? "Sign in" : "Create your account"}</h2>
          {mode === "up" ? (
            <div className="flex flex-col gap-1.5"><Label htmlFor="name">Your name</Label><Input id="name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></div>
          ) : null}
          <div className="flex flex-col gap-1.5"><Label htmlFor="email">Email</Label><Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor="pw">Password</Label><Input id="pw" type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "in" ? "current-password" : "new-password"} /></div>
          {msg ? <div className={`rounded-xl px-4 py-3 text-[13px] ${msg.kind === "error" ? "bg-fail-muted text-fail" : "bg-(--soft) text-ink-2"}`}>{msg.text}</div> : null}
          <Button type="submit" disabled={busy} className="h-11">{busy ? "One moment…" : mode === "in" ? "Sign in" : "Create account"}</Button>
          <button type="button" onClick={() => { setMode(mode === "in" ? "up" : "in"); setMsg(undefined) }} className="text-[13px] text-ink-2 hover:text-foreground">
            {mode === "in" ? "New here? Create an account" : "Already have an account? Sign in"}
          </button>
        </form>
          <div className="w-full max-w-[380px]"><DemoProfiles /></div>
      </section>
    </div>
  )
}
