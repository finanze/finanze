import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { History, Loader2, X } from "lucide-react"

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
import { Sensitive } from "@/components/ui/Sensitive"
import { Switch } from "@/components/ui/Switch"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import {
  discardManualDividend,
  findManualDividends,
  recordManualDividends,
} from "@/services/api"
import type {
  DividendSuggestion,
  ManualDividends,
  ManualTransactionChanges,
} from "@/types/position"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
  ManualDialog,
} from "../ManualDialog"
import { DividendRow } from "./DividendRow"
import {
  dividendTargetKey,
  dividendTotals,
  draftOf,
  draftProblem,
  draftsOf,
  forEachLimited,
  isRate,
  newDividendOf,
  uniqueDividendTargets,
  type DividendDraft,
  type DividendDrafts,
} from "./dividendDrafts"
import { HOLDING_BADGE_CLASS } from "./HoldingRowActions"
import {
  formatQuantity,
  invalidTradeMessage,
  invalidTradeOf,
  unitWords,
  withUnits,
} from "./holdingUtils"
import type { HoldingTarget } from "./TradeHoldingDialog"

// the providers are asked for a few assets at a time
const SEARCHES_AT_ONCE = 3

const SOURCE_NAMES: Record<string, string> = {
  extraetf: "extraETF",
  yfinance: "Yahoo Finance",
}

interface Search {
  // null while it is under way
  result: ManualDividends | null
  drafts: DividendDrafts
  // undefined until typed: what was withheld the last time stands in for it
  rate?: number | null
  // one was just said not to have been received, which can be taken back
  touched?: boolean
  error?: string | null
}

const SEARCHING: Search = { result: null, drafts: {} }

const UNAVAILABLE: ManualDividends = {
  status: "UNAVAILABLE",
  suggestions: [],
  already_recorded: 0,
  unknown_shares: 0,
  first_recorded: null,
  searched_since: null,
  retention_rate: null,
  source: null,
  symbol: null,
}

interface FindDividendsDialogProps {
  // the holdings whose dividends are looked for, null to close it
  targets: HoldingTarget[] | null
  // one whose history has just changed, to look for its dividends again
  changed: HoldingTarget | null
  onClose: () => void
  onRecorded: (
    targets: HoldingTarget[],
    changes: ManualTransactionChanges,
  ) => void
  onCompleteHistory: (target: HoldingTarget) => void
}

/** Looks for the dividends that hand-kept holdings paid and nobody recorded,
 * and records the ones the user confirms. */
export function FindDividendsDialog({
  targets,
  onClose,
  ...props
}: FindDividendsDialogProps) {
  return (
    <ManualDialog open={targets !== null} onClose={onClose} size="xl">
      {targets && (
        <FindDividendsForm
          // opened again for others while it closes, it starts over
          key={targets.map(dividendTargetKey).join()}
          targets={targets}
          onClose={onClose}
          {...props}
        />
      )}
    </ManualDialog>
  )
}

function FindDividendsForm({
  targets,
  changed,
  onClose,
  onRecorded,
  onCompleteHistory,
}: FindDividendsDialogProps & { targets: HoldingTarget[] }) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const holdings = t.management.manualPositions.holdings
  const copy = holdings.dividends
  const assets = useMemo(
    () =>
      uniqueDividendTargets(targets).map(target => ({
        key: dividendTargetKey(target),
        target,
      })),
    [targets],
  )
  const several = assets.length > 1

  const [searches, setSearches] = useState<Record<string, Search>>({})
  // withheld from the assets nothing is known about
  const [commonRate, setCommonRate] = useState<number | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const mounted = useRef(true)

  const patch = useCallback(
    (key: string, change: (search: Search) => Partial<Search>) =>
      setSearches(all => {
        const search = all[key] ?? SEARCHING
        return { ...all, [key]: { ...search, ...change(search) } }
      }),
    [],
  )

  const search = useCallback(
    async (target: HoldingTarget) => {
      const key = dividendTargetKey(target)
      patch(key, () => ({ result: null, drafts: {}, error: null }))
      const result = await findManualDividends(
        target.entityId,
        target.productType,
        target.entryId,
      ).catch(error => {
        console.error("Finding manual dividends failed", error)
        return UNAVAILABLE
      })
      if (!mounted.current) return
      patch(key, () => ({ result, drafts: draftsOf(result) }))
    },
    [patch],
  )

  useEffect(() => {
    mounted.current = true
    void forEachLimited(assets, SEARCHES_AT_ONCE, async ({ target }) => {
      if (mounted.current) await search(target)
    })
    return () => {
      mounted.current = false
    }
    // only when it opens: recording or completing one leaves the rest as is
  }, [])

  useEffect(() => {
    if (changed) void search(changed)
  }, [changed, search])

  const found = assets.map(({ key, target }) => {
    const { result, drafts, rate, touched, error } = searches[key] ?? SEARCHING
    const suggestions = [...(result?.suggestions ?? [])].sort((a, b) =>
      b.ex_date.localeCompare(a.ex_date),
    )
    const pending = suggestions.filter(suggestion => !suggestion.discarded)
    return {
      key,
      target,
      result,
      drafts,
      touched,
      error,
      pending,
      discarded: suggestions.filter(suggestion => suggestion.discarded),
      included: pending.filter(
        suggestion => drafts[suggestion.ex_date]?.included,
      ),
      rate: rate !== undefined ? rate : (result?.retention_rate ?? commonRate),
    }
  })
  type Found = (typeof found)[number]

  const finished = found.filter(asset => asset.result !== null)
  const searching = finished.length < found.length
  // in a search of several, those with nothing to do are only named
  const shown = several
    ? finished.filter(
        asset =>
          asset.pending.length > 0 ||
          asset.touched ||
          (asset.result?.unknown_shares ?? 0) > 0,
      )
    : finished
  const rest = finished.filter(asset => !shown.includes(asset))
  const restWith = (status: ManualDividends["status"]) =>
    rest.filter(asset => asset.result?.status === status)
  const withoutRate = finished.filter(
    asset => asset.pending.length > 0 && asset.result?.retention_rate == null,
  )

  const count = found.reduce((sum, asset) => sum + asset.included.length, 0)
  const canSubmit =
    count > 0 &&
    !searching &&
    !isSaving &&
    found.every(
      asset =>
        asset.included.length === 0 ||
        (isRate(asset.rate) &&
          asset.included.every(
            suggestion => !draftProblem(asset.drafts[suggestion.ex_date]),
          )),
    )

  const changeDraft = (
    key: string,
    exDates: string[],
    changes: Partial<DividendDraft>,
  ) =>
    patch(key, ({ drafts }) => ({
      drafts: {
        ...drafts,
        ...Object.fromEntries(
          exDates.map(exDate => [exDate, { ...drafts[exDate], ...changes }]),
        ),
      },
    }))

  const setDiscarded = async (
    { key, target }: Found,
    suggestion: DividendSuggestion,
    discarded: boolean,
  ) => {
    const apply = (value: boolean) =>
      patch(key, ({ result, drafts }) => ({
        touched: true,
        result: result && {
          ...result,
          suggestions: result.suggestions.map(other =>
            other.ex_date === suggestion.ex_date
              ? { ...other, discarded: value }
              : other,
          ),
        },
        drafts: value
          ? drafts
          : { ...drafts, [suggestion.ex_date]: draftOf(suggestion) },
      }))
    apply(discarded)
    try {
      await discardManualDividend({
        entity_id: target.entityId,
        product_type: target.productType,
        entry_id: target.entryId,
        ex_date: suggestion.ex_date,
        discarded,
      })
    } catch (error) {
      console.error("Discarding a manual dividend failed", error)
      if (mounted.current) apply(!discarded)
      showToast(copy.discardError, "error")
    }
  }

  const record = async ({ target, drafts, included, rate }: Found) => {
    const { transactions } = await recordManualDividends({
      entity_id: target.entityId,
      product_type: target.productType,
      entry_id: target.entryId,
      dividends: included.map(suggestion =>
        newDividendOf(suggestion, drafts[suggestion.ex_date], rate),
      ),
    })
    return transactions
  }

  const handleSubmit = async () => {
    if (!canSubmit) return
    setIsSaving(true)
    const saved: HoldingTarget[] = []
    const changes: ManualTransactionChanges = {
      created: [],
      updated: [],
      deleted: [],
    }
    let failed = false
    for (const asset of found) {
      if (asset.included.length === 0) continue
      try {
        const { created, updated, deleted } = await record(asset)
        changes.created.push(...created)
        changes.updated.push(...updated)
        changes.deleted.push(...deleted)
        saved.push(asset.target)
        const done = new Set(asset.included.map(({ ex_date }) => ex_date))
        patch(asset.key, ({ result }) => ({
          error: null,
          result: result && {
            ...result,
            suggestions: result.suggestions.filter(
              ({ ex_date }) => !done.has(ex_date),
            ),
            already_recorded: result.already_recorded + done.size,
          },
        }))
      } catch (error) {
        console.error("Recording manual dividends failed", error)
        failed = true
        const invalid = invalidTradeOf(error)
        const words = unitWords(holdings.units, asset.target.productType)
        patch(asset.key, () => ({
          error: invalid
            ? invalidTradeMessage(
                invalid,
                holdings.errors as Record<string, string>,
                locale,
                value =>
                  formatQuantity(value, locale, asset.target.productType),
                words,
              )
            : copy.error,
        }))
      }
    }
    setIsSaving(false)
    if (saved.length > 0) onRecorded(saved, changes)
    if (!failed) onClose()
  }

  const plural = (
    texts: { single: string; plural: string },
    amount: number,
  ): string =>
    amount === 1 ? texts.single : texts.plural.replace("{count}", `${amount}`)
  const names = (list: Found[]) =>
    list.map(({ target }) => target.name).join(", ")

  const rateField = (
    id: string,
    label: string,
    value: number | null,
    onValueChange: (value: number | null) => void,
  ) => (
    <div className="flex items-center gap-2">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      <div className="w-20 shrink-0">
        <DecimalInput
          id={id}
          data-testid={id}
          className={cn(
            "h-8 text-xs",
            !isRate(value) && "border-red-600 dark:border-red-400",
          )}
          value={value}
          suffix="%"
          aria-invalid={!isRate(value)}
          disabled={isSaving}
          onValueChange={onValueChange}
        />
      </div>
    </div>
  )

  const unavailable = (list: Found[], text: string) => (
    <p className="text-sm text-muted-foreground">
      {text}{" "}
      <button
        type="button"
        className="font-medium text-primary hover:underline"
        onClick={() =>
          void forEachLimited(list, SEARCHES_AT_ONCE, ({ target }) =>
            search(target),
          )
        }
        data-testid="dividends-retry"
      >
        {t.common.retry}
      </button>
    </p>
  )

  const renderNothing = (asset: Found) => {
    const { result } = asset
    if (result?.status === "UNAVAILABLE") {
      return unavailable([asset], copy.unavailable)
    }
    return (
      <p className="text-sm text-muted-foreground">
        {result?.status === "NOT_IDENTIFIED"
          ? copy.notIdentified
          : result?.searched_since
            ? copy.nothingSince.replace(
                "{date}",
                formatDate(result.searched_since, locale),
              )
            : copy.nothing}
      </p>
    )
  }

  const renderAsset = (asset: Found, index: number) => {
    const { key, target, result, drafts, pending, discarded, included, rate } =
      asset
    if (!result) return null
    const id = `dividends-${index}`
    const words = unitWords(holdings.units, target.productType)
    const source = [
      result.source && (SOURCE_NAMES[result.source] ?? result.source),
      result.symbol,
    ].filter(Boolean)
    const totals = dividendTotals(pending, drafts, rate)
    return (
      <section
        key={key}
        className={cn("space-y-2", several && "rounded-lg border p-3 sm:p-4")}
        data-testid={id}
      >
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className="flex min-w-0 items-center gap-3">
            {pending.length > 0 && (
              <Switch
                size="sm"
                checked={included.length === pending.length}
                onCheckedChange={value =>
                  changeDraft(
                    key,
                    pending.map(({ ex_date }) => ex_date),
                    { included: value },
                  )
                }
                disabled={isSaving}
                aria-label={copy.includeAll.replace("{name}", target.name)}
                data-testid={`${id}-include-all`}
              />
            )}
            <div className="min-w-0">
              {several && (
                <p className="truncate text-sm font-semibold">{target.name}</p>
              )}
              <p className="text-xs text-muted-foreground">
                {[
                  several && target.entityName,
                  ...source,
                  result.already_recorded > 0 &&
                    plural(copy.alreadyRecorded, result.already_recorded),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
          </div>
          {pending.length > 0 &&
            rateField(`${id}-rate`, copy.withholding, rate, value =>
              patch(key, () => ({ rate: value })),
            )}
        </div>

        {result.unknown_shares > 0 && (
          <div
            className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-muted/50 px-3 py-2 text-sm"
            data-testid={`${id}-unknown`}
          >
            <p className="min-w-48 flex-1">
              {withUnits(plural(copy.unknown, result.unknown_shares), words)}
            </p>
            <button
              type="button"
              className={HOLDING_BADGE_CLASS}
              onClick={() => onCompleteHistory(target)}
              disabled={isSaving}
              data-testid={`${id}-complete-history`}
            >
              <History className="h-3.5 w-3.5" />
              {holdings.actions.history}
            </button>
          </div>
        )}

        {pending.length > 0 ? (
          <>
            <ul className="divide-y divide-border/60">
              {pending.map(suggestion => (
                <DividendRow
                  key={suggestion.ex_date}
                  id={`${id}-${suggestion.ex_date}`}
                  suggestion={suggestion}
                  draft={drafts[suggestion.ex_date] ?? draftOf(suggestion)}
                  rate={rate}
                  productType={target.productType}
                  words={words}
                  disabled={isSaving}
                  onChange={changes =>
                    changeDraft(key, [suggestion.ex_date], changes)
                  }
                  onNotReceived={() =>
                    void setDiscarded(asset, suggestion, true)
                  }
                />
              ))}
            </ul>
            {pending.some(suggestion => !suggestion.pay_date_known) && (
              <p className="text-xs text-muted-foreground">{copy.noPayDate}</p>
            )}
            {totals.map(({ currency, gross, withheld }) => (
              <Sensitive key={currency}>
                <p
                  className="text-right text-sm tabular-nums text-muted-foreground"
                  data-testid={`${id}-totals`}
                >
                  {(withheld > 0 ? copy.totals : copy.totalsGross)
                    .replace("{gross}", formatCurrency(gross, locale, currency))
                    .replace(
                      "{withheld}",
                      formatCurrency(withheld, locale, currency),
                    )
                    .replace(
                      "{net}",
                      formatCurrency(gross - withheld, locale, currency),
                    )}
                </p>
              </Sensitive>
            ))}
          </>
        ) : (
          result.unknown_shares === 0 && renderNothing(asset)
        )}

        {discarded.length > 0 && (
          <details data-testid={`${id}-discarded`}>
            <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
              {plural(copy.discarded, discarded.length)}
            </summary>
            <ul className="mt-1 space-y-1">
              {discarded.map(suggestion => (
                <li
                  key={suggestion.ex_date}
                  className="flex items-center justify-between gap-3 text-xs text-muted-foreground"
                >
                  <span>
                    {formatDate(suggestion.date, locale)}
                    {" · "}
                    <Sensitive>
                      {formatCurrency(
                        suggestion.amount,
                        locale,
                        suggestion.currency,
                      )}
                    </Sensitive>
                  </span>
                  <button
                    type="button"
                    className="font-medium text-primary hover:underline"
                    onClick={() => void setDiscarded(asset, suggestion, false)}
                    disabled={isSaving}
                    data-testid={`${id}-${suggestion.ex_date}-restore`}
                  >
                    {copy.restore}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}

        {asset.error && (
          <p
            className="text-sm text-red-600 dark:text-red-400"
            data-testid={`${id}-error`}
          >
            {asset.error}
          </p>
        )}
      </section>
    )
  }

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="dividends-dialog">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0">
        <div className="min-w-0 space-y-1">
          <CardTitle className="text-xl">{copy.title}</CardTitle>
          <p className="text-sm text-muted-foreground">
            {several
              ? copy.descriptionSeveral
              : copy.description.replace(
                  "{name}",
                  assets[0]?.target.name ?? "",
                )}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          disabled={isSaving}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className={cn("space-y-4", DIALOG_BODY_CLASS)}>
        {searching && (
          <p
            className="flex items-center gap-2 text-sm text-muted-foreground"
            role="status"
            data-testid="dividends-searching"
          >
            <Loader2 className="h-4 w-4 animate-spin" />
            {several
              ? copy.searchingSeveral
                  .replace("{done}", `${finished.length}`)
                  .replace("{total}", `${found.length}`)
              : copy.searching}
          </p>
        )}
        {withoutRate.length > 1 && (
          <div className="rounded-md bg-muted/50 px-3 py-2">
            {rateField(
              "dividends-common-rate",
              copy.commonWithholding,
              commonRate,
              setCommonRate,
            )}
          </div>
        )}
        {shown.map(asset => renderAsset(asset, found.indexOf(asset)))}
        {rest.length > 0 && (
          <div className="space-y-1" data-testid="dividends-rest">
            {restWith("DONE").length > 0 && (
              <p className="text-sm text-muted-foreground">
                {copy.nothingSeveral.replace(
                  "{names}",
                  names(restWith("DONE")),
                )}
              </p>
            )}
            {restWith("NOT_IDENTIFIED").length > 0 && (
              <p className="text-sm text-muted-foreground">
                {copy.notIdentifiedSeveral.replace(
                  "{names}",
                  names(restWith("NOT_IDENTIFIED")),
                )}
              </p>
            )}
            {restWith("UNAVAILABLE").length > 0 &&
              unavailable(
                restWith("UNAVAILABLE"),
                copy.unavailableSeveral.replace(
                  "{names}",
                  names(restWith("UNAVAILABLE")),
                ),
              )}
          </div>
        )}
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={onClose} disabled={isSaving}>
          {t.common.cancel}
        </Button>
        <Button
          onClick={handleSubmit}
          disabled={!canSubmit}
          data-testid="dividends-confirm"
        >
          {count > 0 ? plural(copy.confirm, count) : copy.confirmNone}
        </Button>
      </CardFooter>
    </Card>
  )
}
