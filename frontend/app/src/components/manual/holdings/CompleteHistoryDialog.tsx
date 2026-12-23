import { useEffect, useMemo, useState } from "react"
import { X } from "lucide-react"

import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { completeManualHistory, getManualHoldingLots } from "@/services/api"
import type {
  CompleteManualHistoryResponse,
  ManualHoldingLots,
  PurchaseWindow,
} from "@/types/position"
import { parseNumberInput } from "@/utils/manualData"
import { localDay } from "../depositDates"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
  ManualDialog,
} from "../ManualDialog"
import {
  formatQuantity,
  invalidTradeMessage,
  invalidTradeOf,
  unitWords,
  withUnits,
} from "./holdingUtils"
import {
  PurchaseLotsEditor,
  emptyLot,
  lotsToPurchases,
  type LotDraft,
} from "./PurchaseLotsEditor"
import { instrumentOf, type HoldingTarget } from "./TradeHoldingDialog"

interface CompleteHistoryDialogProps {
  target: HoldingTarget | null
  onClose: () => void
  onRecorded: (result: CompleteManualHistoryResponse) => void
}

export function CompleteHistoryDialog({
  target,
  onClose,
  onRecorded,
}: CompleteHistoryDialogProps) {
  return (
    <ManualDialog open={target !== null} onClose={onClose} size="xl">
      {target && (
        <CompleteHistoryForm
          key={target.entryId}
          target={target}
          onClose={onClose}
          onRecorded={onRecorded}
        />
      )}
    </ManualDialog>
  )
}

const windowOf = (windows: PurchaseWindow[], day: string) =>
  windows.find(
    window =>
      (window.after === null || day > window.after) && day <= window.until,
  )

function CompleteHistoryForm({
  target,
  onClose,
  onRecorded,
}: {
  target: HoldingTarget
  onClose: () => void
  onRecorded: (result: CompleteManualHistoryResponse) => void
}) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const ht = t.management.manualPositions.holdings
  const hh = ht.history
  const words = unitWords(ht.units, target.productType, target.symbol)
  const instrument = useMemo(() => instrumentOf(target), [target])

  const [lots, setLots] = useState<ManualHoldingLots | null>(null)
  const [drafts, setDrafts] = useState<LotDraft[]>([])
  const [updateCost, setUpdateCost] = useState(true)
  const [serverError, setServerError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  useModalBackLock(isSubmitting)

  const formatShares = (value: number) =>
    formatQuantity(value, locale, target.productType)
  const errors = ht.errors as Record<string, string>

  useEffect(() => {
    let cancelled = false
    getManualHoldingLots(target.entityId, target.productType, target.entryId)
      .then(result => {
        if (cancelled) return
        setLots(result)
        const first = result.purchase_windows[0]
        setDrafts(first ? [emptyLot({ date: first.until })] : [])
      })
      .catch(() => {
        if (!cancelled) setServerError(hh.error)
      })
    return () => {
      cancelled = true
    }
  }, [target.entityId, target.productType, target.entryId, hh.error])

  const windows = lots?.purchase_windows ?? []
  const purchases = lotsToPurchases(drafts)

  // the same rules the backend applies, said next to the purchase breaking them
  const { lotErrors } = useMemo(() => {
    const result: Record<string, string> = {}
    const room = new Map(windows.map(window => [window, window.shares]))
    const today = localDay()
    for (const draft of drafts) {
      const shares = parseNumberInput(draft.shares)
      if (!draft.date || shares == null) continue
      if (draft.date > today) {
        result[draft.key] = errors.IN_FUTURE
        continue
      }
      const window = windowOf(windows, draft.date)
      if (!window) {
        result[draft.key] = errors.OUTSIDE_HISTORY.replace(
          "{date}",
          formatDate(draft.date, locale),
        )
        continue
      }
      const left = (room.get(window) ?? 0) - shares
      room.set(window, left)
      if (left < -1e-9) {
        result[draft.key] = withUnits(errors.EXCEEDS_HISTORY, words)
          .replace("{date}", formatDate(window.until, locale))
          .replace("{limit}", formatShares(window.shares))
      }
    }
    return { lotErrors: result }
  }, [drafts, windows, locale])

  // what the purchases would make the holding cost, worked out by the backend
  const previewKey =
    purchases && purchases.length > 0 && Object.keys(lotErrors).length === 0
      ? JSON.stringify(purchases)
      : null
  const [preview, setPreview] = useState<CompleteManualHistoryResponse | null>(
    null,
  )
  useEffect(() => {
    setPreview(null)
    setServerError(null)
    if (!previewKey) return
    let cancelled = false
    const timer = setTimeout(() => {
      completeManualHistory({
        entity_id: target.entityId,
        product_type: target.productType,
        entry_id: target.entryId,
        purchases: JSON.parse(previewKey),
        preview: true,
      })
        .then(result => {
          if (!cancelled) setPreview(result)
        })
        .catch(error => {
          if (cancelled) return
          const invalid = invalidTradeOf(error)
          if (invalid) {
            setServerError(
              invalidTradeMessage(invalid, errors, locale, formatShares, words),
            )
          }
        })
    }, 300)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [previewKey, target.entityId, target.productType, target.entryId])
  const offersCost = preview?.can_update_cost ?? false

  const canSubmit =
    purchases !== null &&
    purchases.length > 0 &&
    Object.keys(lotErrors).length === 0 &&
    !isSubmitting

  const handleSubmit = async () => {
    if (!canSubmit || !purchases) return
    setIsSubmitting(true)
    setServerError(null)
    try {
      const result = await completeManualHistory({
        entity_id: target.entityId,
        product_type: target.productType,
        entry_id: target.entryId,
        purchases,
        update_cost: offersCost && updateCost,
      })
      onRecorded(result)
      onClose()
    } catch (error) {
      const invalid = invalidTradeOf(error)
      if (invalid) {
        setServerError(
          invalidTradeMessage(invalid, errors, locale, formatShares, words),
        )
      } else {
        console.error("Complete manual history failed", error)
        showToast(hh.error, "error")
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="complete-history-dialog">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0">
        <div className="min-w-0 space-y-1">
          <CardTitle className="text-xl">{hh.title}</CardTitle>
          <p className="text-sm text-muted-foreground">
            {hh.description.replace("{name}", target.name)}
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
      <CardContent className={cn("space-y-4", DIALOG_BODY_CLASS)}>
        {!lots ? (
          <p className="text-sm text-muted-foreground">{ht.trade.working}</p>
        ) : (
          <>
            <div
              className="-mx-6 space-y-1 bg-muted/50 px-6 py-3 text-sm sm:mx-0 sm:rounded-md sm:px-3 sm:py-2"
              data-testid="complete-history-windows"
            >
              <p>
                {withUnits(hh.existing, words)
                  .replace("{explained}", formatShares(lots.explained_shares))
                  .replace("{shares}", formatShares(lots.shares))}
              </p>
              {windows.length === 0 ? (
                <p className="text-muted-foreground">{hh.nothing}</p>
              ) : (
                windows.map(window => (
                  <p
                    key={`${window.after}-${window.until}`}
                    className="text-muted-foreground"
                  >
                    {withUnits(
                      window.after === null || window.after === undefined
                        ? hh.opening
                        : hh.later.replace(
                            "{after}",
                            formatDate(window.after, locale),
                          ),
                      words,
                    )
                      .replace("{date}", formatDate(window.until, locale))
                      .replace("{until}", formatDate(window.until, locale))
                      .replace("{shares}", formatShares(window.shares))}
                  </p>
                ))
              )}
              <p className="text-xs text-muted-foreground">{hh.limit}</p>
            </div>
            {windows.length > 0 && (
              <>
                <PurchaseLotsEditor
                  lots={drafts}
                  onChange={setDrafts}
                  currency={target.currency}
                  idPrefix="complete-history"
                  lotErrors={lotErrors}
                  productType={target.productType}
                  sharesLabel={words.label}
                  instrument={instrument}
                  bleed
                />
                <button
                  type="button"
                  className="text-sm font-medium text-primary hover:underline"
                  onClick={() => setDrafts([...drafts, emptyLot()])}
                  data-testid="complete-history-add"
                >
                  + {ht.purchases.addAnother}
                </button>
                {offersCost && preview && (
                  <div className="flex items-start gap-2">
                    <Switch
                      id="complete-history-update-cost"
                      data-testid="complete-history-update-cost"
                      checked={updateCost}
                      onCheckedChange={setUpdateCost}
                    />
                    <Label
                      htmlFor="complete-history-update-cost"
                      className="cursor-pointer text-sm"
                    >
                      <Sensitive>
                        {(preview.current_cost == null
                          ? hh.setCost
                          : hh.updateCost
                        )
                          .replace(
                            "{amount}",
                            formatCurrency(
                              preview.cost ?? 0,
                              locale,
                              target.currency,
                            ),
                          )
                          .replace(
                            "{current}",
                            formatCurrency(
                              preview.current_cost ?? 0,
                              locale,
                              target.currency,
                            ),
                          )}
                      </Sensitive>
                    </Label>
                  </div>
                )}
              </>
            )}
          </>
        )}
        {serverError && (
          <p
            className="text-sm text-red-600 dark:text-red-400"
            data-testid="complete-history-error"
          >
            {serverError}
          </p>
        )}
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={onClose} disabled={isSubmitting}>
          {t.common.cancel}
        </Button>
        <Button
          onClick={handleSubmit}
          disabled={!canSubmit}
          data-testid="complete-history-confirm"
        >
          {hh.confirm}
        </Button>
      </CardFooter>
    </Card>
  )
}
