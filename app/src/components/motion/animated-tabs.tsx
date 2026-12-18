import * as React from "react"
import { motion, useReducedMotion } from "motion/react"
import { cn } from "cn"

import { SPRING } from "./tokens"

export type AnimatedTab<T extends string> = { value: T; label: React.ReactNode; count?: number; disabled?: boolean }

/**
 * Pill segmented control with a sliding indicator (shared `layoutId`). Controlled; the parent owns `value`.
 * `tablist` semantics with roving arrow-key focus. Under reduced motion the indicator jumps (no slide).
 */
export function AnimatedTabs<T extends string>({
  tabs, value, onChange, label, layoutId, className, size = "md", fill,
}: {
  tabs: AnimatedTab<T>[]
  value: T
  onChange: (v: T) => void
  label?: string
  layoutId?: string
  /** active-label colour (workspace colour); defaults to foreground */
  accent?: string
  className?: string
  size?: "md" | "lg"
  /** stretch to the full width with equal-width segments (tablet) */
  fill?: boolean
}) {
  const reduce = useReducedMotion()
  const auto = React.useId()
  const lid = layoutId ?? `seg-${auto}`
  const refs = React.useRef<Record<string, HTMLButtonElement | null>>({})
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return
    const enabled = tabs.filter((t) => !t.disabled)
    const i = enabled.findIndex((t) => t.value === value)
    const next = enabled[(i + (e.key === "ArrowRight" ? 1 : enabled.length - 1)) % enabled.length]
    if (!next) return
    e.preventDefault()
    onChange(next.value)
    refs.current[next.value]?.focus()
  }
  return (
    <div role="tablist" aria-label={label} onKeyDown={onKey} className={cn("ee-segmented inline-flex max-w-full", fill ? "w-full" : "w-fit", "items-center gap-0.5 overflow-x-auto rounded-full p-1", className)}>
      {tabs.map((t) => {
        const on = t.value === value
        return (
          <button
            key={t.value}
            ref={(el) => { refs.current[t.value] = el }}
            type="button"
            role="tab"
            aria-selected={on}
            tabIndex={on ? 0 : -1}
            disabled={t.disabled}
            onClick={() => onChange(t.value)}
            className={cn("relative inline-flex items-center justify-center gap-1.5 rounded-full px-4 font-medium", fill && "flex-1", "whitespace-nowrap transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-50", size === "lg" ? "min-h-12 px-5 text-[15px] font-medium" : "h-9 text-[13.5px]", on ? "text-white dark:text-foreground" : "text-ink-3 hover:text-foreground")}
          >
            {on ? (
              <motion.span
                layoutId={lid}
                aria-hidden
                className="ee-segmented-pill absolute inset-0 rounded-full"
                transition={reduce ? { duration: 0 } : SPRING}
              />
            ) : null}
            <span className="relative z-10">{t.label}</span>
            {t.count !== undefined ? <span className="relative z-10 text-[11px] tabular-nums opacity-70">{t.count}</span> : null}
          </button>
        )
      })}
    </div>
  )
}
