import { useEffect, useState } from "react"
import { motion } from "framer-motion"
import { HandCoins, House, PiggyBank } from "lucide-react"
import { LoanCalculator } from "@/components/calculations/loan/LoanCalculator"
import { RentalCalculator } from "@/components/calculations/rental/RentalCalculator"
import { SavingsCalculator } from "@/components/calculations/SavingsCalculator"
import {
  PageTabs,
  useTabSearchParam,
  type PageTab,
} from "@/components/ui/PageTabs"
import { useCalculations, useSessionState } from "@/context/CalculationsContext"
import { useI18n } from "@/i18n"
import { useSkipMountAnimation } from "@/lib/animations"

const CALCULATION_TABS = ["savings", "rental", "loan"] as const
type CalculationTab = (typeof CALCULATION_TABS)[number]

const CALCULATORS = {
  savings: SavingsCalculator,
  rental: RentalCalculator,
  loan: LoanCalculator,
}

export default function CalculationsPage() {
  const { t } = useI18n()
  const skipAnimations = useSkipMountAnimation(true)
  const [lastTab, setLastTab] = useSessionState<CalculationTab>(
    "calculations.tab",
    "savings",
  )
  const [tab, setTab] = useTabSearchParam(CALCULATION_TABS, lastTab)
  // the ones already opened stay mounted, so nothing typed is lost
  const [opened, setOpened] = useState<CalculationTab[]>([tab])

  const { refresh } = useCalculations()

  useEffect(() => {
    setLastTab(tab)
    setOpened(previous =>
      previous.includes(tab) ? previous : [...previous, tab],
    )
  }, [tab, setLastTab])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const tabs: PageTab<CalculationTab>[] = [
    { key: "savings", label: t.calculations.tabs.savings, Icon: PiggyBank },
    { key: "rental", label: t.calculations.tabs.rental, Icon: House },
    { key: "loan", label: t.calculations.tabs.loan, Icon: HandCoins },
  ]

  return (
    <motion.div
      className="space-y-6"
      initial={skipAnimations ? false : { opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
    >
      <div className="flex items-center justify-between gap-2">
        <h1 className="text-3xl font-bold text-gray-900 dark:text-gray-100 shrink-0">
          {t.calculations.title}
        </h1>
      </div>

      <PageTabs
        tabs={tabs}
        active={tab}
        onChange={setTab}
        layoutId="calculations-tab-indicator"
        className="-mt-2"
      />

      {CALCULATION_TABS.filter(key => key === tab || opened.includes(key)).map(
        key => {
          const Calculator = CALCULATORS[key]
          return (
            <div key={key} className={key === tab ? undefined : "hidden"}>
              <Calculator />
            </div>
          )
        },
      )}
    </motion.div>
  )
}
