import { useState } from "react"
import { useI18n } from "@/i18n"
import { Card } from "@/components/ui/Card"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Slider } from "@/components/ui/Slider"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { formatCurrency } from "@/lib/formatters"
import { Sensitive } from "@/components/ui/Sensitive"
import { VacancyToggle } from "@/components/real-estate/VacancyToggle"
import { useCountVacancy } from "@/hooks/useCountVacancy"
import { cn } from "@/lib/utils"
import { pickRentalReturns } from "@/utils/rental"
import type { RentalAnalysis } from "@/types/rental"
import {
  Plus,
  Minus,
  Equal,
  TrendingUp,
  Calculator,
  Landmark,
  Info,
} from "lucide-react"

type Props = {
  currency: string
  isRented: boolean
  analysis: RentalAnalysis | null | undefined
  /** The figures still belong to what was typed before. */
  isUpdating?: boolean
  marginalTaxRate?: number
  onChangeMarginalTaxRate?: (value: number | undefined) => void
  cardClassName?: string
}

const isNegative = (value: number | null | undefined) => (value ?? 0) < 0

export function RealEstateStats({
  currency,
  isRented,
  analysis,
  isUpdating = false,
  marginalTaxRate,
  onChangeMarginalTaxRate,
  cardClassName,
}: Props) {
  const { t, locale } = useI18n()
  const [annual, setAnnual] = useState(false)
  const [countVacancy] = useCountVacancy()

  const returns = pickRentalReturns(analysis, countVacancy)
  const hasOwnCapital = (analysis?.own_capital ?? 0) > 0
  const months = annual ? 12 : 1

  const money = (value: number | null | undefined) =>
    value == null
      ? t.common.notAvailable
      : formatCurrency(value, locale, currency)
  const perPeriod = (monthly: number | null | undefined) =>
    money(monthly == null ? monthly : monthly * months)
  const percent = (fraction: number | null | undefined) =>
    fraction == null ? t.common.notAvailable : `${(fraction * 100).toFixed(2)}%`

  return (
    <Card
      aria-busy={isUpdating}
      className={cn(
        cardClassName ?? "p-4",
        "transition-opacity",
        // only fades when the answer takes long, so typing does not flicker
        isUpdating && "opacity-60 delay-500",
      )}
    >
      <h4 className="font-medium mb-3">{t.realEstate.summary}</h4>

      <div className="grid grid-cols-2 gap-4 text-sm mb-4">
        <div>
          <span className="text-muted-foreground">
            {t.realEstate.labels.totalPurchaseCost}:
          </span>
          <div className="font-medium">
            <Sensitive>{money(analysis?.total_cost)}</Sensitive>
          </div>
        </div>
        <div>
          <span className="text-muted-foreground">
            {t.realEstate.labels.estimatedValue}:
          </span>
          <div className="font-medium">
            <Sensitive>{money(analysis?.market_value)}</Sensitive>
          </div>
        </div>
        <div>
          <span className="text-muted-foreground">
            {t.realEstate.labels.equity}:
          </span>
          <div className="font-medium">
            <Sensitive>{money(analysis?.equity)}</Sensitive>
          </div>
        </div>
        <div>
          <span className="text-muted-foreground">
            {t.realEstate.loans.capitalContributed}:
          </span>
          <div className="font-medium">
            <Sensitive>{money(analysis?.own_capital)}</Sensitive>
          </div>
        </div>
        <div>
          <span className="text-muted-foreground">
            {t.realEstate.loans.totalFinanced}:
          </span>
          <div className="font-medium">
            <Sensitive>{money(analysis?.financed)}</Sensitive>
          </div>
        </div>
      </div>

      {!isRented ? (
        <div className="border-t pt-4 mb-2">
          <div className="mb-3 p-3 bg-red-50 dark:bg-red-900/10 rounded-lg">
            <div className="flex justify-between items-center">
              <span className="text-sm text-red-700 dark:text-red-300 flex items-center gap-2">
                {t.realEstate.labels.totalMonthlyExpenses}
              </span>
              <span className="font-medium text-red-600 text-lg">
                <Sensitive className="text-red-600">
                  {money(analysis?.total_expenses)}
                </Sensitive>
              </span>
            </div>
          </div>
        </div>
      ) : (
        <>
          <div className="border-t pt-4 mb-4">
            <div className="flex justify-between items-center mb-3">
              <h5 className="font-medium text-foreground">
                {t.realEstate.analysis.profitabilityAnalysis}
              </h5>
              <div className="flex items-center gap-1 bg-muted rounded-lg p-1">
                <button
                  type="button"
                  onClick={() => setAnnual(false)}
                  className={`px-3 py-1 text-xs font-medium rounded-md transition-all ${!annual ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"}`}
                >
                  {t.realEstate.analysis.monthly}
                </button>
                <button
                  type="button"
                  onClick={() => setAnnual(true)}
                  className={`px-3 py-1 text-xs font-medium rounded-md transition-all ${annual ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"}`}
                >
                  {t.realEstate.analysis.annual}
                </button>
              </div>
            </div>

            <div className="mb-3 p-3 bg-green-50 dark:bg-green-900/20 rounded-lg">
              <div className="flex justify-between items-center">
                <span className="text-sm text-green-700 dark:text-green-300 flex items-center gap-2">
                  <Plus className="h-4 w-4" />
                  {annual
                    ? t.realEstate.labels.annualIncome
                    : t.realEstate.labels.monthlyIncome}
                </span>
                <span className="font-medium text-green-600 text-lg">
                  <Sensitive className="text-green-600">
                    {perPeriod(returns?.income)}
                  </Sensitive>
                </span>
              </div>
              {analysis?.with_vacancy && (
                <VacancyToggle
                  rate={analysis.vacancy_rate}
                  loss={{
                    amount: (analysis.vacancy_loss ?? 0) * months,
                    currency,
                  }}
                  className="mt-2 text-green-700 dark:text-green-300"
                />
              )}
            </div>

            <div className="mb-3 p-3 bg-red-50 dark:bg-red-900/20 rounded-lg">
              <div className="flex justify-between items-center">
                <span className="text-sm text-red-700 dark:text-red-300 flex items-center gap-2">
                  <Minus className="h-4 w-4" />
                  {annual
                    ? t.realEstate.labels.annualExpenses
                    : t.realEstate.labels.totalMonthlyExpenses}
                </span>
                <span className="font-medium text-red-600 text-lg">
                  <Sensitive className="text-red-600">
                    {perPeriod(analysis?.total_expenses)}
                  </Sensitive>
                </span>
              </div>
              <div className="text-xs text-red-600 dark:text-red-400 mt-1 flex justify-end">
                <span>
                  {t.realEstate.labels.taxDeductible}:{" "}
                  <Sensitive className="text-red-600 dark:text-red-400">
                    {perPeriod(returns?.tax_deductible)}
                  </Sensitive>
                </span>
              </div>
            </div>

            <div className="border-t pt-2 mb-1 p-3 bg-muted/50 rounded-lg">
              <div className="flex justify-between items-center">
                <span className="font-medium text-foreground flex items-center gap-2">
                  <Equal className="h-4 w-4" />
                  {annual
                    ? t.realEstate.analysis.annualCashflow
                    : t.realEstate.analysis.monthlyCashflow}
                </span>
                <span
                  className={`font-bold text-lg ${isNegative(returns?.cashflow) ? "text-red-600" : "text-green-600"}`}
                >
                  <Sensitive>{perPeriod(returns?.cashflow)}</Sensitive>
                </span>
              </div>
              <div className="text-xs text-muted-foreground mt-1 flex justify-end">
                <span>
                  {t.realEstate.labels.taxableAmount}:{" "}
                  <Sensitive>{perPeriod(returns?.taxable_base)}</Sensitive>
                </span>
              </div>
            </div>
            {/* space before KPI cards */}
            <div className="mb-4" />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm mb-4">
              <div className="p-3 bg-blue-50 dark:bg-blue-900/20 rounded-lg">
                <div className="flex flex-col gap-0.5">
                  <span className="text-blue-700 dark:text-blue-300 flex items-center gap-2 font-medium">
                    <TrendingUp className="h-4 w-4" />
                    {t.realEstate.labels.roi}
                  </span>
                  <div className="font-bold text-lg text-blue-600 dark:text-blue-400">
                    <Sensitive className="text-blue-600 dark:text-blue-400">
                      {percent(returns?.roi)}
                    </Sensitive>
                  </div>
                </div>
                <div className="text-xs text-blue-600 dark:text-blue-400 mt-1">
                  {t.realEstate.labels.roiDescription}
                </div>
              </div>
              <div className="p-3 bg-purple-50 dark:bg-purple-900/20 rounded-lg">
                <div className="flex flex-col gap-0.5">
                  <span className="text-purple-700 dark:text-purple-300 flex items-center gap-2 font-medium">
                    <Calculator className="h-4 w-4" />
                    {t.realEstate.labels.coc}
                    {analysis && !hasOwnCapital && (
                      <Popover>
                        <PopoverTrigger asChild>
                          <span
                            className="ml-1 inline-flex items-center cursor-help align-middle"
                            aria-label={t.common.viewDetails}
                            title={t.common.viewDetails}
                          >
                            <Info className="h-3.5 w-3.5 opacity-70 hover:opacity-100" />
                          </span>
                        </PopoverTrigger>
                        <PopoverContent className="w-80 text-xs">
                          {t.realEstate.popovers.cocNotApplicable}
                        </PopoverContent>
                      </Popover>
                    )}
                  </span>
                  <div
                    className={`font-bold text-lg ${returns?.coc != null ? (isNegative(returns.coc) ? "text-red-600 dark:text-red-400" : "text-green-600 dark:text-green-400") : "text-muted-foreground"}`}
                  >
                    <Sensitive>{percent(returns?.coc)}</Sensitive>
                  </div>
                </div>
                <div className="text-xs text-purple-600 dark:text-purple-400 mt-1">
                  {t.realEstate.labels.cocDescription}
                </div>
              </div>
              {/* Total Return (CoC + Amortization) */}
              <div className="p-3 bg-teal-50 dark:bg-teal-900/20 rounded-lg">
                <div className="flex flex-col gap-0.5">
                  <span className="text-teal-700 dark:text-teal-300 flex items-center gap-2 font-medium">
                    <Calculator className="h-4 w-4" />
                    {t.realEstate.labels.totalReturn}
                  </span>
                  <div
                    className={`font-bold text-lg ${returns?.coc_with_amortization != null ? "text-teal-600 dark:text-teal-400" : "text-muted-foreground"}`}
                  >
                    <Sensitive className="text-teal-600 dark:text-teal-400">
                      {percent(returns?.coc_with_amortization)}
                    </Sensitive>
                  </div>
                </div>
                <div className="text-xs text-teal-600 dark:text-teal-400 mt-1">
                  {t.realEstate.labels.totalReturnDescription}
                </div>
              </div>
              {/* ROE (always based on annual net cashflow before taxes) */}
              <div className="p-3 bg-indigo-50 dark:bg-indigo-900/20 rounded-lg">
                <div className="flex flex-col gap-0.5">
                  <span className="text-indigo-700 dark:text-indigo-300 flex items-center gap-2 font-medium">
                    <TrendingUp className="h-4 w-4" />
                    {t.realEstate.labels.roe}
                  </span>
                  <div
                    className={`font-bold text-lg ${returns?.roe != null ? "text-indigo-600 dark:text-indigo-400" : "text-muted-foreground"}`}
                  >
                    <Sensitive className="text-indigo-600 dark:text-indigo-400">
                      {percent(returns?.roe)}
                    </Sensitive>
                  </div>
                </div>
                <div className="text-xs text-indigo-600 dark:text-indigo-400 mt-1">
                  {t.realEstate.labels.roeDescription}
                </div>
              </div>
              {/* Net CoC (after tax) - show only if marginal tax rate is provided */}
              {typeof marginalTaxRate !== "undefined" && (
                <div className="p-3 bg-amber-50 dark:bg-amber-900/20 rounded-lg">
                  <div className="flex flex-col gap-0.5">
                    <span className="text-amber-700 dark:text-amber-300 flex items-center gap-2 font-medium">
                      <Calculator className="h-4 w-4" />
                      {t.realEstate.labels.netCoC}
                    </span>
                    <div
                      className={`font-bold text-lg ${returns?.net_coc != null ? (isNegative(returns.net_coc) ? "text-red-600 dark:text-red-400" : "text-green-600 dark:text-green-400") : "text-muted-foreground"}`}
                    >
                      <Sensitive>{percent(returns?.net_coc)}</Sensitive>
                    </div>
                  </div>
                  <div className="text-xs text-amber-600 dark:text-amber-400 mt-1">
                    {t.realEstate.labels.netCoCDescription}
                  </div>
                </div>
              )}
            </div>

            {(onChangeMarginalTaxRate || marginalTaxRate !== undefined) && (
              <div className="border-t pt-4">
                <h5 className="font-medium mb-3 text-foreground">
                  {t.realEstate.analysis.fiscalEstimation}
                </h5>
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-3">
                    <Label className="m-0">
                      {t.realEstate.labels.marginalTaxRate}
                    </Label>
                    {onChangeMarginalTaxRate ? (
                      <div className="relative w-28">
                        <DecimalInput
                          value={marginalTaxRate ? marginalTaxRate * 100 : ""}
                          onValueChange={v => {
                            if (!onChangeMarginalTaxRate) return
                            if (v == null) {
                              onChangeMarginalTaxRate(undefined)
                            } else {
                              onChangeMarginalTaxRate(v / 100)
                            }
                          }}
                          placeholder={t.realEstate.placeholders.example24}
                          className="pr-8 h-8 text-sm"
                        />
                        <span className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground text-xs">
                          %
                        </span>
                      </div>
                    ) : (
                      <div className="text-sm text-muted-foreground">
                        <Sensitive className="text-muted-foreground">
                          {marginalTaxRate !== undefined
                            ? `${(marginalTaxRate * 100).toFixed(2)}%`
                            : t.common.notAvailable}
                        </Sensitive>
                      </div>
                    )}
                  </div>
                  {onChangeMarginalTaxRate && (
                    <Slider
                      value={
                        marginalTaxRate != null ? marginalTaxRate * 100 : null
                      }
                      onValueChange={v => onChangeMarginalTaxRate(v / 100)}
                      min={0}
                      max={60}
                      step={0.5}
                      showValue={false}
                      aria-label={t.realEstate.labels.marginalTaxRate}
                    />
                  )}
                  {marginalTaxRate ? (
                    <div className="text-sm space-y-2">
                      <div className="flex justify-between py-2 px-3 bg-orange-50 dark:bg-orange-900/20 rounded">
                        <span className="text-orange-700 dark:text-orange-300 flex items-center gap-2">
                          <Landmark className="h-4 w-4" />
                          {annual
                            ? t.realEstate.labels.estimatedAnnualTax
                            : t.realEstate.labels.estimatedMonthlyTax}
                        </span>
                        <span className="font-medium text-orange-600">
                          <Sensitive className="text-orange-600">
                            {perPeriod(returns?.tax)}
                          </Sensitive>
                        </span>
                      </div>
                      <div className="border-t pt-2 mb-2 p-3 bg-green-50 dark:bg-green-900/20 rounded">
                        <div className="flex justify-between items-center">
                          <span className="font-medium text-foreground flex items-center gap-2">
                            <Calculator className="h-4 w-4" />
                            {annual
                              ? t.realEstate.analysis.profitAfterTaxes
                              : t.realEstate.analysis.monthlyAfterTaxProfit}
                          </span>
                          <span
                            className={`font-bold text-lg ${isNegative(returns?.net_cashflow) ? "text-red-600" : "text-green-600"}`}
                          >
                            <Sensitive>
                              {perPeriod(returns?.net_cashflow)}
                            </Sensitive>
                          </span>
                        </div>
                        {/* Break-even (discreet) under NET cashflow */}
                        <div className="text-xs text-muted-foreground mt-1 flex justify-end">
                          <span className="inline-flex items-center gap-1">
                            {t.realEstate.labels.breakEven}{" "}
                            {returns?.payback_months != null ? (
                              <Sensitive className="text-muted-foreground">
                                {`${Math.ceil(returns.payback_months)} ${t.realEstate.labels.months} (~${(returns.payback_months / 12).toFixed(1)} ${t.realEstate.labels.years})`}
                              </Sensitive>
                            ) : (
                              <>
                                {t.common.notAvailable}
                                {analysis && !hasOwnCapital && (
                                  <Popover>
                                    <PopoverTrigger asChild>
                                      <span
                                        className="ml-1 inline-flex items-center cursor-help align-middle"
                                        aria-label={t.common.viewDetails}
                                        title={t.common.viewDetails}
                                      >
                                        <Info className="h-3.5 w-3.5 opacity-70 hover:opacity-100" />
                                      </span>
                                    </PopoverTrigger>
                                    <PopoverContent className="w-80 text-xs">
                                      {
                                        t.realEstate.popovers
                                          .breakEvenNotApplicable
                                      }
                                    </PopoverContent>
                                  </Popover>
                                )}
                              </>
                            )}
                          </span>
                        </div>
                      </div>
                    </div>
                  ) : null}
                  <div className="text-xs text-muted-foreground">
                    {t.realEstate.analysis.loanInterestNote}
                  </div>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </Card>
  )
}

export default RealEstateStats
