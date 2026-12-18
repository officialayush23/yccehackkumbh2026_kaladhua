import * as React from "react"
import { motion, useReducedMotion } from "motion/react"

import { DUR, EASE_OUT } from "./tokens"

/** Route change: fade + 6px rise (opacity only under prefers-reduced-motion). Re-keys on `routeKey`. */
export function PageTransition({ routeKey, className, children }: { routeKey: string; className?: string; children: React.ReactNode }) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      key={routeKey}
      className={className}
      initial={reduce ? { opacity: 0 } : { opacity: 0, y: 6 }}
      animate={reduce ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: DUR.base, ease: EASE_OUT }}
    >
      {children}
    </motion.div>
  )
}

/** Master/detail swap: quick fade + 4px rise whenever `swapKey` changes (detail panes, tab panels). */
export function FadeSwap({ swapKey, className, children }: { swapKey: string; className?: string; children: React.ReactNode }) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      key={swapKey}
      className={className}
      initial={reduce ? { opacity: 0 } : { opacity: 0, y: 4 }}
      animate={reduce ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: DUR.fast + 0.03, ease: EASE_OUT }}
    >
      {children}
    </motion.div>
  )
}

/** Screen-level fade/slide for the tablet app (minimal motion). */
export function ScreenTransition({ screenKey, className, children }: { screenKey: string; className?: string; children: React.ReactNode }) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      key={screenKey}
      className={className}
      initial={reduce ? { opacity: 0 } : { opacity: 0, x: 14 }}
      animate={reduce ? { opacity: 1 } : { opacity: 1, x: 0 }}
      transition={{ duration: DUR.base, ease: EASE_OUT }}
    >
      {children}
    </motion.div>
  )
}
