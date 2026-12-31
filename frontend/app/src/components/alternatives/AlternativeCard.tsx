import { AnimatePresence, motion } from "framer-motion"
import {
  ChevronDown,
  CircleCheckBig,
  Coins,
  CircleX,
  Info,
  RefreshCw,
  Tag,
  Trash2,
} from "lucide-react"
import { useI18n } from "@/i18n"
import { Badge } from "@/components/ui/Badge"
import { Button } from "@/components/ui/Button"
import { Card } from "@/components/ui/Card"
import { EntityBadge } from "@/components/ui/EntityBadge"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { Sensitive } from "@/components/ui/Sensitive"
import { SourceBadge } from "@/components/ui/SourceBadge"
import { ManualPositionActions } from "@/components/manual/ManualPositionActions"
import {
  formatCompactCurrency,
  formatCurrency,
  formatDate,
  formatGainLoss,
  formatNumber,
  formatPercentage,
  lowercaseLabel,
} from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { DataSource } from "@/types"
import { AlternativeState, type AlternativeValuation } from "@/types/position"
import {
  gainOf,
  isStake,
  multipleOf,
  type AlternativeHolding,
} from "@/utils/alternatives"
import { AlternativeFigure } from "./AlternativeFigure"
import { formatMultiple, stateLabel } from "./alternativeLabels"

const TAX_RELIEF_YEARS = 3

interface AlternativeCardProps {
  holding: AlternativeHolding
  /** Its value in the user's currency, when it is another one. */
  convertedValue: string | null
  share: number
  color: string
  expanded: boolean
  highlighted: boolean
  unsaved: boolean
  /** Kept by hand, so its sales and payments are told here. */
  manual: boolean
  onToggle: () => void
  onEntityClick: () => void
  onSourceClick: () => void
  onUpdateValue: () => void
  onDeleteValuation: (valuation: AlternativeValuation) => void
  onSell: () => void
  onLose: () => void
  onRecordPayment: () => void
  onSettle: () => void
  onEdit: () => void
  onDelete: () => void
  cardRef: (element: HTMLDivElement | null) => void
}

function taxReliefEnd(start: string): Date {
  const date = new Date(start)
  date.setFullYear(date.getFullYear() + TAX_RELIEF_YEARS)
  return date
}

export function AlternativeCard({
  holding,
  convertedValue,
  share,
  color,
  expanded,
  highlighted,
  unsaved,
  manual,
  onToggle,
  onEntityClick,
  onSourceClick,
  onUpdateValue,
  onDeleteValuation,
  onSell,
  onLose,
  onRecordPayment,
  onSettle,
  onEdit,
  onDelete,
  cardRef,
}: AlternativeCardProps) {
  const { t, locale } = useI18n()
  const copy = t.alternatives
  const stake = isStake(holding)
  const { info } = holding

  const money = (amount: number) =>
    formatCurrency(amount, locale, holding.currency)
  const gain = gainOf(holding)
  const multiple = multipleOf(
    holding.value,
    holding.collected,
    holding.invested,
  )
  const showsGain = holding.valued || holding.collected > 0
  const gainColor =
    Math.abs(gain) < 0.005
      ? "text-muted-foreground"
      : gain > 0
        ? "text-green-500"
        : "text-red-500"

  const interestLabel = [
    holding.interestRate != null
      ? formatPercentage(holding.interestRate * 100, locale)
      : null,
    info?.variable_interest ? copy.variable : null,
  ]
    .filter(Boolean)
    .join(" + ")

  const subtitle = stake
    ? holding.valued
      ? copy.valuedOn.replace("{date}", formatDate(holding.valueDate, locale))
      : copy.neverValued
    : [
        interestLabel || null,
        holding.maturity
          ? copy.dueOn.replace("{date}", formatDate(holding.maturity, locale))
          : null,
      ]
        .filter(Boolean)
        .join(" · ")

  const soldUntold = !manual && stake && holding.state === AlternativeState.SOLD
  const canRegister = !unsaved && Boolean(holding.entityId)
  const canValue = stake && canRegister && Boolean(holding.key)

  return (
    <Card
      ref={cardRef}
      className={cn(
        "border-l-4 transition-all overflow-hidden",
        unsaved
          ? "ring-2 ring-offset-0 ring-blue-400/60 dark:ring-blue-500/40"
          : highlighted && "ring-2 ring-offset-0 ring-primary",
      )}
      style={{ borderLeftColor: color }}
      data-testid="alternative-card"
    >
      <div
        className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1.5 p-4 cursor-pointer transition-colors hover:bg-accent/40 sm:grid-rows-[auto_1fr]"
        onClick={event => {
          if ((event.target as HTMLElement).closest("[data-no-expand]")) return
          onToggle()
        }}
        onKeyDown={event => {
          if (event.target !== event.currentTarget) return
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault()
            onToggle()
          }
        }}
        role="button"
        tabIndex={0}
        aria-expanded={expanded}
      >
        <h3 className="text-base sm:text-lg font-semibold leading-tight">
          {holding.name}
        </h3>
        <div className="order-last col-span-2 space-y-1.5 sm:col-span-1">
          <div className="flex items-center gap-1.5 flex-wrap">
            <Badge className="text-xs">{stateLabel(holding.state, t)}</Badge>
            <span data-no-expand>
              <EntityBadge name={holding.entity} onClick={onEntityClick} />
            </span>
            <Badge variant="outline">
              {t.enums.alternativeCategory[holding.category]}
            </Badge>
            {holding.source !== DataSource.REAL && (
              <span data-no-expand>
                <SourceBadge
                  source={holding.source}
                  title={t.management?.source}
                  className="text-[0.65rem]"
                  onClick={onSourceClick}
                />
              </span>
            )}
            {unsaved && (
              <span className="text-[0.65rem] font-semibold text-blue-600 dark:text-blue-400">
                {t.management.unsavedChanges}
              </span>
            )}
          </div>
          {subtitle && (
            <p className="text-xs text-muted-foreground">{subtitle}</p>
          )}
        </div>
        <div className="flex items-center gap-2 self-start sm:row-span-2">
          <div className="text-right space-y-0.5">
            <div className="text-base sm:text-lg font-semibold leading-tight">
              <Sensitive>
                <FormattedMarketValue
                  value={money(holding.value)}
                  locale={locale}
                />
              </Sensitive>
            </div>
            {convertedValue && (
              <div className="text-xs text-muted-foreground">
                <Sensitive>{convertedValue}</Sensitive>
              </div>
            )}
            {stake ? (
              showsGain ? (
                <div className={cn("text-xs font-medium", gainColor)}>
                  <Sensitive>
                    {formatGainLoss(gain, locale, holding.currency)}
                    {multiple !== null &&
                      ` · ${formatMultiple(multiple, locale)}`}
                  </Sensitive>
                </div>
              ) : (
                <div className="text-xs text-muted-foreground">
                  {copy.atCost}
                </div>
              )
            ) : (
              <div className="text-xs text-muted-foreground">
                {holding.collected > 0 ? (
                  <Sensitive>
                    {copy.collectedAmount.replace(
                      "{amount}",
                      money(holding.collected),
                    )}
                  </Sensitive>
                ) : (
                  copy.nothingCollected
                )}
              </div>
            )}
          </div>
          <ChevronDown
            className={cn(
              "h-4 w-4 text-muted-foreground transition-transform duration-200",
              expanded && "rotate-180",
            )}
          />
        </div>
      </div>
      <AnimatePresence initial={false}>
        {expanded && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.2, ease: "easeInOut" }}
            className="overflow-hidden"
          >
            <div className="px-4 pb-4">
              <div className="border-t border-border/50 pt-3 space-y-4">
                {soldUntold && (
                  <p className="flex items-start gap-2 text-sm text-muted-foreground">
                    <Info className="mt-0.5 h-4 w-4 shrink-0" />
                    {copy.soldUntold.replace("{entity}", holding.entity)}
                  </p>
                )}
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-2.5 text-sm">
                  <AlternativeFigure
                    label={t.investments.historicSection.invested}
                  >
                    <Sensitive>{money(holding.invested)}</Sensitive>
                  </AlternativeFigure>
                  <AlternativeFigure label={copy.investedOn}>
                    {formatDate(holding.start, locale)}
                  </AlternativeFigure>
                  <AlternativeFigure label={copy.collected}>
                    <Sensitive>{money(holding.collected)}</Sensitive>
                  </AlternativeFigure>
                  {!stake && (
                    <>
                      {interestLabel && (
                        <AlternativeFigure label={copy.annualInterest}>
                          {interestLabel}
                        </AlternativeFigure>
                      )}
                      {holding.maturity && (
                        <AlternativeFigure label={t.investments.maturity}>
                          {formatDate(holding.maturity, locale)}
                        </AlternativeFigure>
                      )}
                      {info?.interest_payment && (
                        <AlternativeFigure label={copy.interestPayment}>
                          {
                            t.enums.alternativeInterestPayment[
                              info.interest_payment
                            ]
                          }
                        </AlternativeFigure>
                      )}
                      {holding.expectedProfit != null &&
                        holding.expectedProfit > 0 && (
                          <AlternativeFigure
                            label={t.investments.expectedProfit}
                          >
                            <Sensitive>
                              {money(holding.expectedProfit)}
                            </Sensitive>
                          </AlternativeFigure>
                        )}
                    </>
                  )}
                  {stake && (
                    <>
                      {info?.shares != null && (
                        <AlternativeFigure label={copy.shares}>
                          <Sensitive>
                            {formatNumber(info.shares, locale)}
                          </Sensitive>
                        </AlternativeFigure>
                      )}
                      {info?.entry_company_value != null && (
                        <AlternativeFigure label={copy.entryCompanyValue}>
                          {formatCompactCurrency(
                            info.entry_company_value,
                            locale,
                            holding.currency,
                          )}
                        </AlternativeFigure>
                      )}
                      {info?.company_value != null && (
                        <AlternativeFigure label={copy.companyValue}>
                          {formatCompactCurrency(
                            info.company_value,
                            locale,
                            holding.currency,
                          )}
                        </AlternativeFigure>
                      )}
                      {info?.tax_relief && (
                        <AlternativeFigure label={copy.taxRelief}>
                          {copy.taxReliefUntil.replace(
                            "{date}",
                            formatDate(taxReliefEnd(holding.start), locale),
                          )}
                        </AlternativeFigure>
                      )}
                    </>
                  )}
                  <AlternativeFigure
                    label={t.investments.ofInvestmentType.replace(
                      "{type}",
                      lowercaseLabel(t.common.alternatives, locale),
                    )}
                  >
                    <Sensitive>{formatPercentage(share, locale)}</Sensitive>
                  </AlternativeFigure>
                </div>

                {stake && (
                  <section className="space-y-1">
                    <h4 className="text-xs font-medium text-muted-foreground">
                      {copy.valuations}
                    </h4>
                    <ul className="divide-y divide-border/50 text-sm">
                      {holding.valuations.map(valuation => (
                        <li
                          key={valuation.id}
                          className="flex items-center gap-3 py-1.5"
                        >
                          <span className="w-24 shrink-0 whitespace-nowrap text-muted-foreground">
                            {formatDate(valuation.date, locale)}
                          </span>
                          <span className="min-w-0 flex-1 break-words">
                            {valuation.note || copy.noteless}
                          </span>
                          <span className="tabular-nums">
                            <Sensitive>{money(valuation.value)}</Sensitive>
                          </span>
                          {canRegister && (
                            <button
                              type="button"
                              className="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-red-500/10 hover:text-red-600 dark:hover:text-red-400"
                              aria-label={copy.deleteValuation.action}
                              title={copy.deleteValuation.action}
                              onClick={() => onDeleteValuation(valuation)}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </li>
                      ))}
                      <li className="flex items-center gap-3 py-1.5">
                        <span className="w-24 shrink-0 whitespace-nowrap text-muted-foreground">
                          {formatDate(holding.start, locale)}
                        </span>
                        <span className="min-w-0 flex-1 break-words">
                          {copy.purchasePrice}
                        </span>
                        <span className="tabular-nums">
                          <Sensitive>{money(holding.invested)}</Sensitive>
                        </span>
                        {canRegister && holding.valuations.length > 0 && (
                          <span className="w-7" />
                        )}
                      </li>
                    </ul>
                  </section>
                )}

                {holding.payments.length > 0 && (
                  <section className="space-y-1">
                    <h4 className="text-xs font-medium text-muted-foreground">
                      {copy.payments}
                    </h4>
                    <ul className="divide-y divide-border/50 text-sm">
                      {holding.payments.map(payment => (
                        <li
                          key={payment.id}
                          className="flex items-center gap-3 py-1.5"
                        >
                          <span className="w-24 shrink-0 whitespace-nowrap text-muted-foreground">
                            {formatDate(payment.date, locale)}
                          </span>
                          <span className="min-w-0 flex-1 break-words">
                            {t.enums.transactionType[payment.type]}
                          </span>
                          <span className="tabular-nums">
                            <Sensitive>{money(payment.amount)}</Sensitive>
                          </span>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                {((manual && canRegister) || canValue) && (
                  <div className="flex flex-wrap items-center gap-2 border-t border-border/30 pt-3">
                    {canValue && (
                      <Button
                        size="sm"
                        className="gap-2"
                        onClick={onUpdateValue}
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        {copy.actions.updateValue}
                      </Button>
                    )}
                    {manual && stake && (
                      <>
                        <Button
                          variant="outline"
                          size="sm"
                          className="gap-2"
                          onClick={onSell}
                        >
                          <Tag className="h-3.5 w-3.5" />
                          {copy.actions.sell}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="gap-2"
                          onClick={onLose}
                        >
                          <CircleX className="h-3.5 w-3.5" />
                          {copy.actions.lose}
                        </Button>
                      </>
                    )}
                    {manual && !stake && (
                      <>
                        <Button
                          variant="outline"
                          size="sm"
                          className="gap-2"
                          onClick={onRecordPayment}
                        >
                          <Coins className="h-3.5 w-3.5" />
                          {copy.actions.recordPayment}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="gap-2"
                          onClick={onSettle}
                        >
                          <CircleCheckBig className="h-3.5 w-3.5" />
                          {t.management.manualPositions.actions.settle}
                        </Button>
                      </>
                    )}
                  </div>
                )}
                {manual && (
                  <div className="flex items-center justify-end gap-0.5 border-t border-border/30 pt-2">
                    <ManualPositionActions
                      onEdit={onEdit}
                      onDelete={onDelete}
                    />
                  </div>
                )}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </Card>
  )
}
