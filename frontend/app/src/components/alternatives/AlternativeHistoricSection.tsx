import { useState, type Ref } from "react"
import { useNavigate } from "react-router-dom"
import { AnimatePresence, motion } from "framer-motion"
import { ChevronDown, ReceiptText, RotateCcw, Trash2 } from "lucide-react"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import type { useHistoricPagination } from "@/hooks/useHistoricPagination"
import { fadeListItem } from "@/lib/animations"
import { Badge } from "@/components/ui/Badge"
import { BADGE_BUTTON_CLASS } from "@/components/ui/badgeButton"
import { Button } from "@/components/ui/Button"
import { Card } from "@/components/ui/Card"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import { EntityBadge } from "@/components/ui/EntityBadge"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { Sensitive } from "@/components/ui/Sensitive"
import { SortControl } from "@/components/ui/SortControl"
import { SourceBadge } from "@/components/ui/SourceBadge"
import { DeleteHistoricEntryDialog } from "@/components/manual/DeleteHistoricEntryDialog"
import {
  formatCurrency,
  formatDate,
  formatGainLoss,
  formatPercentage,
} from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { unsettleManualInvestment } from "@/services/api"
import { DataSource } from "@/types"
import type { AlternativeEntry } from "@/types/historic"
import type { AlternativeStructure } from "@/types/position"
import { closedStateOf, multipleOf } from "@/utils/alternatives"
import { AlternativeFigure } from "./AlternativeFigure"
import { categoryLabel, formatMultiple, stateLabel } from "./alternativeLabels"

interface AlternativeHistoricSectionProps {
  historic: ReturnType<typeof useHistoricPagination>
  structure: AlternativeStructure | null
  filteredByEntity: boolean
  colorOf: (category: string) => string
  sectionRef: Ref<HTMLDivElement>
  onEntityClick: (entityId: string) => void
  onChanged: (entityId: string) => void
}

export function AlternativeHistoricSection({
  historic,
  structure,
  filteredByEntity,
  colorOf,
  sectionRef,
  onEntityClick,
  onChanged,
}: AlternativeHistoricSectionProps) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const navigate = useNavigate()
  const copy = t.investments.historicSection
  const unsettleCopy = t.management.manualPositions.unsettle

  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [unsettling, setUnsettling] = useState<AlternativeEntry | null>(null)
  const [isUnsettling, setIsUnsettling] = useState(false)
  const [deleting, setDeleting] = useState<AlternativeEntry | null>(null)

  const entries = (historic.entries as AlternativeEntry[]).filter(
    entry =>
      entry.effective_maturity &&
      (structure === null || entry.structure === structure),
  )

  const handleUnsettle = async () => {
    if (!unsettling) return
    setIsUnsettling(true)
    try {
      await unsettleManualInvestment(unsettling.id)
      showToast(unsettleCopy.success, "success")
      onChanged(unsettling.entity.id)
      setUnsettling(null)
    } catch (error) {
      console.error("Unsettle manual investment failed", error)
      showToast(unsettleCopy.error, "error")
    } finally {
      setIsUnsettling(false)
    }
  }

  const renderEntry = (entry: AlternativeEntry) => {
    const isExpanded = expanded[entry.id] ?? false
    const money = (amount: number) =>
      formatCurrency(amount, locale, entry.currency)
    const returned = entry.net_return ?? 0
    const result = returned - entry.invested
    const resultColor =
      Math.abs(result) < 0.005
        ? "text-muted-foreground"
        : result > 0
          ? "text-green-500"
          : "text-red-500"
    const multiple = multipleOf(0, returned, entry.invested)
    const state = closedStateOf(entry)
    const toggle = () =>
      setExpanded(prev => ({ ...prev, [entry.id]: !isExpanded }))

    return (
      <Card
        key={entry.id}
        className="overflow-hidden border-l-4"
        style={{ borderLeftColor: colorOf(entry.category) }}
        data-testid="closed-alternative-card"
      >
        <div
          className="grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1.5 p-4 transition-colors hover:bg-accent/40 sm:grid-rows-[auto_1fr]"
          onClick={event => {
            if ((event.target as HTMLElement).closest("[data-no-expand]")) {
              return
            }
            toggle()
          }}
          onKeyDown={event => {
            if (event.target !== event.currentTarget) return
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault()
              toggle()
            }
          }}
          role="button"
          tabIndex={0}
          aria-expanded={isExpanded}
        >
          <h3 className="text-base sm:text-lg font-semibold leading-tight">
            {entry.name}
          </h3>
          <div className="order-last col-span-2 space-y-1.5 sm:col-span-1">
            <div className="flex flex-wrap items-center gap-1.5">
              {state && (
                <Badge variant="secondary">{stateLabel(state, t)}</Badge>
              )}
              <span data-no-expand>
                <EntityBadge
                  name={entry.entity.name}
                  onClick={() => onEntityClick(entry.entity.id)}
                />
              </span>
              <Badge variant="outline">
                {categoryLabel(entry.category, t)}
              </Badge>
              {entry.source === DataSource.MANUAL && (
                <SourceBadge
                  source={DataSource.MANUAL}
                  title={t.management?.source}
                  className="text-[0.65rem]"
                />
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              {t.alternatives.closedOn.replace(
                "{date}",
                formatDate(entry.effective_maturity, locale),
              )}
            </p>
          </div>
          <div className="flex items-center gap-2 self-start sm:row-span-2">
            <div className="space-y-0.5 text-right">
              <div className="text-base sm:text-lg font-semibold leading-tight">
                <Sensitive>
                  <FormattedMarketValue
                    value={money(returned)}
                    locale={locale}
                  />
                </Sensitive>
              </div>
              <div className={cn("text-xs font-medium", resultColor)}>
                <Sensitive>
                  {formatGainLoss(result, locale, entry.currency)}
                </Sensitive>
              </div>
            </div>
            <ChevronDown
              className={cn(
                "h-4 w-4 text-muted-foreground transition-transform duration-200",
                isExpanded && "rotate-180",
              )}
            />
          </div>
        </div>
        <AnimatePresence initial={false}>
          {isExpanded && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }}
              transition={{ duration: 0.2, ease: "easeInOut" }}
              className="overflow-hidden"
            >
              <div className="px-4 pb-4">
                <div className="space-y-4 border-t border-border/50 pt-3">
                  <div className="grid grid-cols-2 gap-x-6 gap-y-2.5 text-sm sm:grid-cols-3">
                    <AlternativeFigure label={copy.invested}>
                      <Sensitive>{money(entry.invested)}</Sensitive>
                    </AlternativeFigure>
                    <AlternativeFigure label={t.alternatives.investedOn}>
                      {formatDate(entry.last_invest_date, locale)}
                    </AlternativeFigure>
                    <AlternativeFigure label={t.alternatives.collected}>
                      <Sensitive>{money(returned)}</Sensitive>
                    </AlternativeFigure>
                    {multiple !== null && (
                      <AlternativeFigure label={t.alternatives.multiple}>
                        <Sensitive>
                          {formatMultiple(multiple, locale)}
                        </Sensitive>
                      </AlternativeFigure>
                    )}
                    {entry.interest_rate != null && entry.interest_rate > 0 && (
                      <AlternativeFigure label={t.alternatives.annualInterest}>
                        {formatPercentage(entry.interest_rate * 100, locale)}
                      </AlternativeFigure>
                    )}
                    {(
                      [
                        [copy.interests, entry.interests],
                        [copy.fees, entry.fees],
                        [copy.retentions, entry.retentions],
                      ] as [string, number | null | undefined][]
                    ).map(
                      ([label, amount]) =>
                        Boolean(amount) && (
                          <AlternativeFigure key={label} label={label}>
                            <Sensitive>{money(amount ?? 0)}</Sensitive>
                          </AlternativeFigure>
                        ),
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {entry.related_txs.length > 0 && (
                      <button
                        type="button"
                        className={BADGE_BUTTON_CLASS}
                        onClick={() =>
                          navigate(
                            `/transactions?historic_entry_id=${entry.id}`,
                          )
                        }
                      >
                        <ReceiptText className="h-3.5 w-3.5" />
                        {copy.viewTransactions}
                      </button>
                    )}
                    {entry.source === DataSource.MANUAL && (
                      <>
                        <button
                          type="button"
                          className={BADGE_BUTTON_CLASS}
                          onClick={() => setUnsettling(entry)}
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          {t.management.manualPositions.actions.unsettle}
                        </button>
                        <button
                          type="button"
                          className={cn(
                            BADGE_BUTTON_CLASS,
                            "text-red-600 dark:text-red-400",
                          )}
                          onClick={() => setDeleting(entry)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          {t.management.manualPositions.actions.deleteRecord}
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </Card>
    )
  }

  return (
    <>
      <motion.section
        ref={sectionRef}
        variants={fadeListItem}
        initial="hidden"
        animate="show"
        className="space-y-4"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-xl font-semibold">{copy.heading}</h2>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t.common.refresh}
            onClick={historic.reload}
            disabled={historic.isLoading}
          >
            <RotateCcw
              size={16}
              className={cn(historic.isLoading && "animate-spin")}
            />
          </Button>
        </div>

        <SortControl
          options={[
            { value: "maturity", label: copy.sortMaturity },
            { value: "last_invest_date", label: copy.sortStartDate },
            { value: "invested", label: copy.sortInvested },
          ]}
          value={historic.sortBy}
          onChange={historic.setSortBy}
          order={historic.sortOrder}
          onOrderChange={historic.setSortOrder}
        />

        {historic.error ? (
          <Card className="flex flex-col gap-3 p-6 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <h3 className="text-base font-semibold text-red-500 dark:text-red-400">
                {t.common.error}
              </h3>
              <p className="text-sm text-muted-foreground">{historic.error}</p>
            </div>
            <Button size="sm" onClick={historic.reload}>
              {t.common.retry}
            </Button>
          </Card>
        ) : !historic.hasLoaded ? (
          <Card className="flex items-center justify-center gap-3 p-6 text-sm text-muted-foreground">
            <LoadingSpinner size="sm" />
            <span>{t.common.loading}</span>
          </Card>
        ) : (
          <div className="space-y-3">
            {entries.length === 0 && !historic.hasMore ? (
              <Card className="p-10 text-center text-sm text-muted-foreground">
                {filteredByEntity ? copy.emptyFiltered : copy.empty}
              </Card>
            ) : (
              entries.map(renderEntry)
            )}
            <div ref={historic.sentinelRef} />
            {historic.isLoadingMore && (
              <div className="flex items-center justify-center gap-3 py-4 text-sm text-muted-foreground">
                <LoadingSpinner size="sm" />
                <span>{t.common.loading}</span>
              </div>
            )}
          </div>
        )}
      </motion.section>

      <ConfirmationDialog
        isOpen={unsettling !== null}
        title={unsettleCopy.title}
        message={unsettleCopy.message}
        confirmText={unsettleCopy.confirm}
        cancelText={t.common.cancel}
        isLoading={isUnsettling}
        onCancel={() => setUnsettling(null)}
        onConfirm={handleUnsettle}
      />
      {deleting && (
        <DeleteHistoricEntryDialog
          isOpen
          onClose={() => setDeleting(null)}
          entryId={deleting.id}
          hasRelatedTxs={deleting.related_txs.length > 0}
          onSubmitted={() => onChanged(deleting.entity.id)}
        />
      )}
    </>
  )
}
