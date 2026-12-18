import { motion, useReducedMotion } from "motion/react"
import { cn } from "cn"

/** Subtle thin progress bar for running jobs. `fraction` 0..1 = determinate (smooth); undefined = indeterminate sweep. */
export function RunningBar({ fraction, className, label }: { fraction?: number; className?: string; label?: string }) {
  const reduce = useReducedMotion()
  const det = typeof fraction === "number" && Number.isFinite(fraction)
  const pct = det ? Math.max(0, Math.min(1, fraction)) * 100 : 0
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={det ? Math.round(pct) : undefined}
      className={cn("relative h-1 w-full overflow-hidden rounded-full bg-(--track)", className)}
    >
      {det ? (
        <motion.div className="h-full rounded-full bg-primary" initial={false} animate={{ width: `${pct}%` }} transition={{ duration: reduce ? 0 : 0.3, ease: "easeOut" }} />
      ) : reduce ? (
        <div className="h-full w-1/3 rounded-full bg-primary opacity-70" />
      ) : (
        <motion.div className="absolute inset-y-0 w-1/3 rounded-full bg-primary" initial={{ left: "-35%" }} animate={{ left: "105%" }} transition={{ duration: 1.4, ease: "easeInOut", repeat: Infinity }} />
      )}
    </div>
  )
}
