import * as React from "react"
import { useSearchParams } from "react-router-dom"

import { AnimatedTabs } from "@/components/motion/animated-tabs"
import { ADMIN_TABS, type AdminTab } from "@/lib/nav"
import { DataPage } from "@/pages/data"
import { EvaluationPage } from "@/pages/evaluation"
import { InvestigatePage } from "@/pages/investigate"
import { MethodsPage } from "@/pages/methods"
import { MissionsPage } from "@/pages/missions"
import { SpectrumPage } from "@/pages/spectrum"

const PAGES: Record<AdminTab, React.ComponentType> = {
  data: DataPage,
  evaluation: EvaluationPage,
  investigate: InvestigatePage,
  missions: MissionsPage,
  spectrum: SpectrumPage,
  methods: MethodsPage,
}

const isTab = (v: string | null): v is AdminTab => ADMIN_TABS.some((t) => t.value === v)

export function AdminPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get("tab")
  const tab: AdminTab = isTab(q) ? q : "data"
  const Page = PAGES[tab]
  return (
    <>
      <AnimatedTabs
        label="Admin sections"
        layoutId="admin-tab"
        tabs={ADMIN_TABS.map((t) => ({ value: t.value, label: t.label }))}
        value={tab}
        onChange={(v) => setParams({ tab: v })}
      />
      <Page key={tab} />
    </>
  )
}
