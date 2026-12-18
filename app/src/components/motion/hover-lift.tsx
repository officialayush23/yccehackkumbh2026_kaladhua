import * as React from "react"
import { motion, useReducedMotion } from "motion/react"

import { SPRING } from "./tokens"

/** Card hover: rises 2px and the shadow deepens (shadow via .ee-lift CSS). No movement under reduced motion (shadow only). */
export function HoverLift({ className, children, ...rest }: { className?: string; children?: React.ReactNode } & Omit<React.HTMLAttributes<HTMLDivElement>, "onDrag" | "onDragStart" | "onDragEnd" | "onAnimationStart" | "style">) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      className={["ee-lift", className].filter(Boolean).join(" ")}
      whileHover={reduce ? undefined : { y: -2 }}
      transition={SPRING}
      {...rest}
    >
      {children}
    </motion.div>
  )
}
