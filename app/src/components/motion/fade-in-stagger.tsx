import * as React from "react"
import { motion, useReducedMotion } from "motion/react"

import { DUR, EASE_OUT, STAGGER_CAP, STAGGER_HARD_LIMIT, STAGGER_STEP } from "./tokens"

type Tag = "div" | "li" | "tr" | "section" | "article"
const TAGS = { div: motion.div, li: motion.li, tr: motion.tr, section: motion.section, article: motion.article } as const

/**
 * One list/card/row that fades in with a 6px rise. `index` drives the delay: the first `cap` items
 * stagger (30 ms apart), later ones share the last delay, and from `STAGGER_HARD_LIMIT` on nothing animates
 * (large tables stay cheap). Reduced motion: opacity only.
 */
export function FadeInStagger({
  index = 0,
  cap = STAGGER_CAP,
  as = "div",
  className,
  children,
  ...rest
}: { index?: number; cap?: number; as?: Tag; className?: string; children?: React.ReactNode } & Omit<React.HTMLAttributes<HTMLElement>, "onDrag" | "onDragStart" | "onDragEnd" | "onAnimationStart" | "style">) {
  const reduce = useReducedMotion()
  const Comp = TAGS[as] as React.ElementType
  if (index >= STAGGER_HARD_LIMIT) {
    const Plain = as as React.ElementType
    return <Plain className={className} {...rest}>{children}</Plain>
  }
  const delay = Math.min(index, cap) * STAGGER_STEP
  return (
    <Comp
      className={className}
      initial={reduce ? { opacity: 0 } : { opacity: 0, y: 6 }}
      animate={reduce ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: DUR.base, ease: EASE_OUT, delay }}
      {...rest}
    >
      {children}
    </Comp>
  )
}
