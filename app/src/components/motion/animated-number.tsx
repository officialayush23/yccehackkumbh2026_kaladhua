import * as React from "react"
import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react"

/** KPI number: counts up with a soft spring on mount and on change. Static under reduced motion. */
export function AnimatedNumber({ value, decimals = 0, className }: { value: number; decimals?: number; className?: string }) {
  const reduce = useReducedMotion()
  const fmt = React.useCallback((v: number) => v.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }), [decimals])
  const mv = useMotionValue(0)
  const spring = useSpring(mv, { stiffness: 120, damping: 26, mass: 1 })
  const text = useTransform(spring, (v) => fmt(Number.isFinite(v) ? v : 0))
  React.useEffect(() => { mv.set(Number.isFinite(value) ? value : 0) }, [mv, value])
  if (reduce || !Number.isFinite(value)) return <span className={className}>{Number.isFinite(value) ? fmt(value) : String(value)}</span>
  return <motion.span className={className} aria-label={fmt(value)}>{text}</motion.span>
}
