import React from "react"
import { useI18n } from "@/i18n"
import { Navigate, useNavigate } from "react-router-dom"
import { Card } from "@/components/ui/Card"
import {
  CalendarSync,
  ChartPie,
  HandCoins,
  type LucideIcon,
} from "lucide-react"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { usePinnedShortcuts } from "@/context/PinnedShortcutsContext"
import type { PinnedShortcutId } from "@/context/PinnedShortcutsContext"

export default function ManagementPage() {
  const { t } = useI18n()
  const navigate = useNavigate()
  const { isPinned } = usePinnedShortcuts()
  const [isDesktop, setIsDesktop] = React.useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 768 : false,
  )

  React.useEffect(() => {
    const handleResize = () => setIsDesktop(window.innerWidth >= 768)
    window.addEventListener("resize", handleResize)
    return () => window.removeEventListener("resize", handleResize)
  }, [])

  type ManagementRoute = {
    path: string
    label: string
    Icon: LucideIcon
    color: string
    description: string
    assetId: PinnedShortcutId
  }

  const managementRoutes = React.useMemo<ManagementRoute[]>(
    () => [
      {
        path: "/management/cashflow",
        label: t.management.cashflow,
        Icon: ChartPie,
        color:
          "bg-amber-100 text-amber-600 dark:bg-amber-900 dark:text-amber-300",
        description: t.management.cashflowDescription,
        assetId: "management-cashflow",
      },
      {
        path: "/management/recurring",
        label: t.management.recurringMoney,
        Icon: CalendarSync,
        color: "bg-blue-100 text-blue-600 dark:bg-blue-900 dark:text-blue-300",
        description: t.management.recurringMoneyDescription,
        assetId: "management-recurring",
      },
      {
        path: "/management/pending",
        label: t.management.pendingMoney,
        Icon: HandCoins,
        color:
          "bg-green-100 text-green-600 dark:bg-green-900 dark:text-green-300",
        description: t.management.pendingMoneyDescription,
        assetId: "management-pending",
      },
    ],
    [
      t.management.recurringMoney,
      t.management.recurringMoneyDescription,
      t.management.pendingMoney,
      t.management.pendingMoneyDescription,
      t.management.cashflow,
      t.management.cashflowDescription,
    ],
  )

  const sortedRoutes = React.useMemo(() => {
    return managementRoutes
      .map(route => ({ ...route, pinned: isPinned(route.assetId) }))
      .sort((a, b) => Number(b.pinned) - Number(a.pinned))
  }, [managementRoutes, isPinned])

  if (isDesktop) {
    return <Navigate to="/management/cashflow" replace />
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">{t.management.title}</h1>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {sortedRoutes.map(route => (
          <Card
            key={route.path}
            className="relative p-6 transition-all cursor-pointer group hover:shadow-lg"
            onClick={() => navigate(route.path)}
          >
            <div
              className={`absolute top-0 right-0 transition-opacity ${
                route.pinned
                  ? "opacity-100"
                  : "opacity-100 md:[@media(hover:hover)_and_(pointer:fine)]:opacity-0 md:group-hover:opacity-100"
              }`}
            >
              <div className="h-9 w-9 rounded-full flex items-center justify-center">
                <PinAssetButton
                  assetId={route.assetId}
                  size="icon"
                  className={
                    route.pinned
                      ? "hover:bg-transparent focus-visible:bg-transparent active:bg-transparent rotate-[10deg]"
                      : "text-gray-400 md:text-current hover:bg-transparent focus-visible:bg-transparent active:bg-transparent"
                  }
                />
              </div>
            </div>
            <div className="flex items-center space-x-4">
              <div className={`p-3 rounded-lg ${route.color}`}>
                <route.Icon className="h-6 w-6" />
              </div>
              <div className="flex-1">
                <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">
                  {route.label}
                </h3>
                <p className="text-sm text-gray-600 dark:text-gray-400 mt-1">
                  {route.description}
                </p>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </div>
  )
}
