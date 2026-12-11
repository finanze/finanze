import { useEffect, useMemo, useState } from "react"
import { X } from "lucide-react"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { DatePicker } from "@/components/ui/DatePicker"
import { Switch } from "@/components/ui/Switch"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { getCurrencySymbol, cn } from "@/lib/utils"
import {
  getManualDepositTransactions,
  settleManualDeposit,
} from "@/services/api"
import type { ManualTransactionChanges } from "@/types/position"
import {
  contractualInterest,
  daysBetween,
  defaultPayoutDay,
  localDay,
  toLocalDay,
} from "./depositDates"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
  ManualDialog,
} from "./ManualDialog"

export const RETENTION_PRESETS = [19, 26, 33]

const RETENTION_PREFERENCE_KEY = "manualDeposits.retentionPercent"

/** The withholding percentage applied on the last settlement, if any. */
export function readRetentionPreference(): number | null {
  try {
    const stored = localStorage.getItem(RETENTION_PREFERENCE_KEY)
    if (stored == null) return null
    const value = Number(stored)
    return RETENTION_PRESETS.includes(value) ? value : null
  } catch {
    return null
  }
}

function writeRetentionPreference(value: number | null) {
  try {
    if (value == null) {
      localStorage.removeItem(RETENTION_PREFERENCE_KEY)
    } else {
      localStorage.setItem(RETENTION_PREFERENCE_KEY, String(value))
    }
  } catch {
    // a preference that cannot be kept is simply not remembered
  }
}

export interface SettleDepositTarget {
  entityId: string
  entryId: string
  name: string
  entityName: string
  amount: number
  currency: string
  interestRate: number
  creation: string
  maturity: string
}

interface SettleDepositDialogProps {
  target: SettleDepositTarget | null
  onClose: () => void
  onSettled: (changes: ManualTransactionChanges) => void
}

const round2 = (value: number) => Math.round(value * 100) / 100

export function SettleDepositDialog({
  target,
  onClose,
  onSettled,
}: SettleDepositDialogProps) {
  return (
    <ManualDialog open={target !== null} onClose={onClose}>
      {target && (
        <SettleDepositForm
          key={target.entryId}
          target={target}
          onClose={onClose}
          onSettled={onSettled}
        />
      )}
    </ManualDialog>
  )
}

function SettleDepositForm({
  target,
  onClose,
  onSettled,
}: {
  target: SettleDepositTarget
  onClose: () => void
  onSettled: (changes: ManualTransactionChanges) => void
}) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const st = t.management.manualPositions.deposits.settle

  const creation = toLocalDay(target.creation)
  const maturity = toLocalDay(target.maturity)
  const today = localDay()
  const symbol = getCurrencySymbol(target.currency)

  const [payoutDate, setPayoutDate] = useState(() => defaultPayoutDay(maturity))
  const [interestInput, setInterestInput] = useState<number | null>(null)
  const [retentions, setRetentions] = useState<number | null>(0)
  const [retentionPreset, setRetentionPreset] = useState<number | null>(
    readRetentionPreference,
  )
  const [hasInvestmentTx, setHasInvestmentTx] = useState<boolean | null>(null)
  const [createInvestmentTx, setCreateInvestmentTx] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)

  useEffect(() => {
    let cancelled = false
    getManualDepositTransactions(target.entityId, target.entryId)
      .then(({ transactions }) => {
        if (!cancelled) {
          setHasInvestmentTx(transactions.some(tx => tx.type === "INVESTMENT"))
        }
      })
      .catch(() => {
        if (!cancelled) setHasInvestmentTx(false)
      })
    return () => {
      cancelled = true
    }
  }, [target.entityId, target.entryId])

  const contractDays = Math.max(
    daysBetween(creation, payoutDate < maturity ? payoutDate : maturity),
    0,
  )
  const contractInterest = useMemo(
    () =>
      contractualInterest(
        target.amount,
        target.interestRate,
        creation,
        maturity,
        payoutDate,
      ),
    [target.amount, target.interestRate, creation, maturity, payoutDate],
  )
  const interests = interestInput ?? contractInterest
  const resolvedRetentions =
    retentionPreset != null
      ? round2((interests * retentionPreset) / 100)
      : (retentions ?? 0)
  const netInterest = round2(interests - resolvedRetentions)
  const received = round2(target.amount + netInterest)

  const daysLate = maturity ? daysBetween(maturity, payoutDate) : 0
  const payoutError = !payoutDate
    ? st.validation.payoutRequired
    : payoutDate < creation
      ? st.validation.payoutBeforeCreation
      : payoutDate > today
        ? st.validation.payoutInFuture
        : null
  const retentionError =
    resolvedRetentions > interests
      ? st.validation.retentionsAboveInterest
      : null
  const canSubmit =
    !payoutError && !retentionError && interests >= 0 && !isSubmitting

  const formatAmount = (value: number) =>
    formatCurrency(value, locale, target.currency)

  const handleSubmit = async () => {
    if (!canSubmit) return
    setIsSubmitting(true)
    try {
      const { transactions } = await settleManualDeposit({
        entity_id: target.entityId,
        entry_id: target.entryId,
        payout_date: payoutDate,
        interests: round2(interests),
        retentions: resolvedRetentions,
        create_investment_tx: hasInvestmentTx === false && createInvestmentTx,
      })
      if (retentionPreset != null) {
        writeRetentionPreference(retentionPreset)
      } else if (resolvedRetentions === 0) {
        writeRetentionPreference(null)
      }
      onSettled(transactions)
      onClose()
    } catch (error) {
      console.error("Settle manual deposit failed", error)
      showToast(st.error, "error")
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="settle-deposit-dialog">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0">
        <div className="space-y-1 min-w-0">
          <CardTitle className="text-xl">{st.title}</CardTitle>
          <p className="text-sm text-muted-foreground truncate">
            {target.name} · {target.entityName}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          disabled={isSubmitting}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className={cn("space-y-5", DIALOG_BODY_CLASS)}>
        <div className="flex flex-wrap gap-x-4 gap-y-1 rounded-md bg-muted/50 px-3 py-2 text-sm">
          <span>
            <span className="text-muted-foreground">{st.principal} </span>
            <Sensitive>
              <span className="font-medium">{formatAmount(target.amount)}</span>
            </Sensitive>
          </span>
          <span>
            <span className="text-muted-foreground">{st.rate} </span>
            <span className="font-medium">
              {(target.interestRate * 100).toFixed(2)}%
            </span>
          </span>
          <span>
            <span className="text-muted-foreground">{st.maturity} </span>
            <span className="font-medium">{formatDate(maturity, locale)}</span>
          </span>
        </div>

        <div className="space-y-2">
          <Label htmlFor="settle-deposit-payout-date">{st.payoutDate}</Label>
          <DatePicker
            id="settle-deposit-payout-date"
            value={payoutDate}
            onChange={setPayoutDate}
          />
          {payoutError ? (
            <p className="text-xs text-red-600 dark:text-red-400">
              {payoutError}
            </p>
          ) : daysLate > 0 ? (
            <p className="text-xs text-muted-foreground">
              {(daysLate === 1
                ? st.payoutLateSingle
                : st.payoutLatePlural
              ).replace("{days}", String(daysLate))}
            </p>
          ) : daysLate < 0 ? (
            <p className="text-xs text-amber-600 dark:text-amber-400">
              {st.payoutEarly}
            </p>
          ) : null}
        </div>

        <div className="space-y-2">
          <Label htmlFor="settle-deposit-interest">{st.interests}</Label>
          <DecimalInput
            id="settle-deposit-interest"
            data-testid="settle-deposit-interest"
            value={interests}
            onValueChange={value => setInterestInput(value ?? 0)}
            prefix={symbol}
          />
          <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            <span>
              {st.interestsHint
                .replace("{days}", String(contractDays))
                .replace("{amount}", formatAmount(contractInterest))}
            </span>
            {interestInput != null && interestInput !== contractInterest && (
              <button
                type="button"
                className="font-medium text-primary hover:underline"
                onClick={() => setInterestInput(null)}
              >
                {st.interestsReset}
              </button>
            )}
          </div>
        </div>

        <div className="space-y-2">
          <Label htmlFor="settle-deposit-retention">{st.retentions}</Label>
          <DecimalInput
            id="settle-deposit-retention"
            data-testid="settle-deposit-retention"
            value={resolvedRetentions}
            onValueChange={value => {
              setRetentionPreset(null)
              setRetentions(value ?? 0)
            }}
            prefix={symbol}
          />
          <div className="grid grid-cols-3 gap-2">
            {RETENTION_PRESETS.map(preset => (
              <Button
                key={preset}
                type="button"
                size="sm"
                variant={retentionPreset === preset ? "default" : "outline"}
                aria-pressed={retentionPreset === preset}
                data-testid={`settle-deposit-retention-${preset}`}
                onClick={() =>
                  setRetentionPreset(current =>
                    current === preset ? null : preset,
                  )
                }
              >
                {preset}%
              </Button>
            ))}
          </div>
          {retentionError ? (
            <p className="text-xs text-red-600 dark:text-red-400">
              {retentionError}
            </p>
          ) : (
            interests > 0 && (
              <p className="text-xs text-muted-foreground">
                {st.retentionsHint.replace(
                  "{percent}",
                  `${((resolvedRetentions / interests) * 100).toFixed(1)}%`,
                )}
              </p>
            )
          )}
        </div>

        <div
          className="rounded-md border border-border bg-muted/40 px-4 py-3"
          data-testid="settle-deposit-net"
        >
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-sm text-muted-foreground">{st.net}</span>
            <Sensitive>
              <span className="text-lg font-semibold">
                {formatAmount(received)}
              </span>
            </Sensitive>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            {st.netBreakdown
              .replace("{principal}", formatAmount(target.amount))
              .replace("{interest}", formatAmount(netInterest))}
          </p>
        </div>

        {hasInvestmentTx === false && (
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Switch
                id="settle-deposit-create-investment"
                data-testid="settle-deposit-create-investment"
                checked={createInvestmentTx}
                onCheckedChange={setCreateInvestmentTx}
              />
              <Label
                htmlFor="settle-deposit-create-investment"
                className="cursor-pointer text-sm"
              >
                {st.createInvestmentTx.replace(
                  "{date}",
                  formatDate(creation, locale),
                )}
              </Label>
            </div>
            <p className="text-xs text-muted-foreground pl-11">
              {st.createInvestmentTxHint}
            </p>
          </div>
        )}
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={onClose} disabled={isSubmitting}>
          {t.common.cancel}
        </Button>
        <Button
          onClick={handleSubmit}
          disabled={!canSubmit}
          data-testid="settle-deposit-confirm"
          className={cn(isSubmitting && "opacity-80")}
        >
          {st.confirm}
        </Button>
      </CardFooter>
    </Card>
  )
}
