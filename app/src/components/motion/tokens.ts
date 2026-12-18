/** Shared motion tokens. Industrial QC tool: calm, short, no bounce. */
export const SPRING = { type: "spring", stiffness: 300, damping: 30, mass: 0.9 } as const
export const EASE_OUT = [0.22, 0.9, 0.3, 1] as const
export const DUR = { fast: 0.15, base: 0.2, slow: 0.3 } as const
/** Max items that get their own stagger delay; the rest appear together. */
export const STAGGER_CAP = 12
/** Beyond this many items nothing animates at all (large tables). */
export const STAGGER_HARD_LIMIT = 50
export const STAGGER_STEP = 0.03
