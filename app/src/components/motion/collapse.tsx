import * as React from "react"
import { AnimatePresence, motion, useReducedMotion } from "motion/react"

import { DUR, EASE_OUT } from "./tokens"

/** Height-animated disclosure. Opacity only under reduced motion. */
export function Collapse({ open, className, children }: { open: boolean; className?: string; children: React.ReactNode }) {
  const reduce = useReducedMotion()
  return (
    <AnimatePresence initial={false}>
      {open ? (
        <motion.div
          key="c"
          className={className}
          style={{ overflow: "hidden" }}
          initial={reduce ? { opacity: 0 } : { height: 0, opacity: 0 }}
          animate={reduce ? { opacity: 1 } : { height: "auto", opacity: 1 }}
          exit={reduce ? { opacity: 0 } : { height: 0, opacity: 0 }}
          transition={{ duration: DUR.base, ease: EASE_OUT }}
        >
          {children}
        </motion.div>
      ) : null}
    </AnimatePresence>
  )
}
