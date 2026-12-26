import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { History, Loader2, X } from "lucide-react"

import { useI18n } from "@/i18n"
import { BADGE_BUTTON_CLASS } from "@/components/ui/badgeButton"
import { useAppContext } from "@/context/AppContext"
import { useCountryName } from "@/hooks/useCountryName"
import { useDetectedCountry } from "@/hooks/useDetectedCountry"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { Checkbox } from "@/components/ui/Checkbox"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Sensitive } from "@/components/ui/Sensitive"
import { detectCountry } from "@/lib/deviceCountry"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import {
  applyManualSplit,
  discardManualDividend,
  discardManualSplit,
  findManualDividends,
  findManualSplits,
  recordManualDividends,
} from "@/services/api"
import type {
  ApplyManualSplitResponse,
  DividendSuggestion,
  ManualDividends,
  ManualTransactionChanges,
  SplitSuggestion,
  WithholdingEstimate,
} from "@/types/position"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
  ManualDialog,
} from "../ManualDialog"
import { DiscardedSuggestions } from "./DiscardedSuggestions"
import { DividendRate } from "./DividendRate"
import { DividendRow } from "./DividendRow"
import { SplitNotice } from "./SplitNotice"
import { WithholdingChoice } from "./WithholdingChoice"
import {
  commonWithholding,
  dividendTargetKey,
  dividendTotals,
  draftOf,
  draftProblem,
  draftsOf,
  forEachLimited,
  isRate,
  newDividendOf,
  uniqueDividendTargets,
  withholdingOf,
  withholdingWays,
  type AssetWithholding,
  type DividendDraft,
  type DividendDrafts,
} from "./dividendDrafts"
import { HoldingLogo } from "./HoldingLogo"
import {
  canSplit,
  formatQuantity,
  invalidTradeMessage,
  invalidTradeOf,
  splitName,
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
  splits: SplitSuggestion[]
  // null while it is under way, or waiting for what to do with a split: how
  // many shares were paid dividends depends on it
  result: ManualDividends | null
  drafts: DividendDrafts
  // withheld from this asset alone, when it is said
  rate?: number
  // one was just said not to have been received, which can be taken back
  touched?: boolean
  error?: string | null
}

const SEARCHING: Search = { splits: [], result: null, drafts: {} }

const UNAVAILABLE: ManualDividends = {
  status: "UNAVAILABLE",
  suggestions: [],
  already_recorded: 0,
  unknown_shares: 0,
  first_recorded: null,
  searched_since: null,
  retention_rate: null,
  retention_as_estimated: false,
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
  onSplitApplied: (
    target: HoldingTarget,
    response: ApplyManualSplitResponse,
  ) => void
  onCompleteHistory: (target: HoldingTarget) => void
}

/** Looks for the dividends that hand-kept holdings paid and the splits they
 * went through that nobody recorded, and records the ones the user confirms. */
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
  onSplitApplied,
  onCompleteHistory,
}: FindDividendsDialogProps & { targets: HoldingTarget[] }) {
  const { t, locale } = useI18n()
  const { settings, saveSettings, showToast } = useAppContext()
  const countryName = useCountryName()
  const detected = useDetectedCountry()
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
  const only = several ? null : assets[0]?.target
  const texts = assets.some(({ target }) => canSplit(target.productType))
    ? holdings.splits
    : copy

  const [searches, setSearches] = useState<Record<string, Search>>({})
  // undefined until typed: each one has what is known of it
  const [typedRate, setTypedRate] = useState<number>()
  // which of the ways each entity may withhold is its own
  const [ways, setWays] = useState<Record<string, number>>({})
  const [isSaving, setIsSaving] = useState(false)
  useModalBackLock(isSaving)
  // closing it does not undo what was already saved
  const [hasSaved, setHasSaved] = useState(false)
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
      const { entityId, productType, entryId } = target
      patch(key, () => ({ ...SEARCHING, error: null }))
      let result = UNAVAILABLE
      try {
        if (canSplit(productType)) {
          const { suggestions: splits } = await findManualSplits(
            entityId,
            productType,
            entryId,
          )
          if (!mounted.current) return
          patch(key, () => ({ splits }))
          if (splits.some(split => !split.discarded)) return
        }
        const { code, isFallback } = await detectCountry()
        result = await findManualDividends(
          entityId,
          productType,
          entryId,
          isFallback ? undefined : code,
        )
      } catch (error) {
        console.error("Finding manual dividends failed", error)
      }
      if (!mounted.current) return
      patch(key, () => ({ result, drafts: draftsOf(result) }))
    },
    [patch],
  )

  const searchAll = useCallback(
    (list: HoldingTarget[]) => {
      // the ones waiting for their turn are under way too
      list.forEach(target => patch(dividendTargetKey(target), () => SEARCHING))
      void forEachLimited(list, SEARCHES_AT_ONCE, async target => {
        if (mounted.current) await search(target)
      })
    },
    [patch, search],
  )

  useEffect(() => {
    mounted.current = true
    searchAll(assets.map(({ target }) => target))
    return () => {
      mounted.current = false
    }
    // only when it opens: recording or completing one leaves the rest as is
  }, [])

  useEffect(() => {
    if (changed) void search(changed)
  }, [changed, search])

  const residence = settings.general.taxResidenceCountry
  const found = assets.map(({ key, target }) => {
    const { splits, drafts, rate, touched, error, ...searched } =
      searches[key] ?? SEARCHING
    // one at a time, as each changes the shares the next one finds
    const split = splits.find(({ discarded }) => !discarded)
    const result = split ? null : searched.result
    const suggestions = [...(result?.suggestions ?? [])].sort((a, b) =>
      b.ex_date.localeCompare(a.ex_date),
    )
    const pending = suggestions.filter(suggestion => !suggestion.discarded)
    return {
      key,
      target,
      split,
      discardedSplits: splits.filter(({ discarded }) => discarded),
      result,
      drafts,
      touched,
      error,
      pending,
      discarded: suggestions.filter(suggestion => suggestion.discarded),
      included: pending.filter(
        suggestion => drafts[suggestion.ex_date]?.included,
      ),
      hasOwnRate: rate !== undefined,
      withholding: {
        typed: rate ?? typedRate,
        last: result?.retention_rate ?? null,
        lastAsEstimated: result?.retention_as_estimated ?? false,
        way: ways[target.entityId],
        hasResidence: !!residence,
      } satisfies AssetWithholding,
    }
  })
  type Found = (typeof found)[number]

  const untyped = found.flatMap(({ pending, withholding }) =>
    pending.map(suggestion =>
      withholdingOf(suggestion, undefined, {
        ...withholding,
        typed: undefined,
      }),
    ),
  )
  const common = commonWithholding(untyped)?.rate
  const generalRate =
    typedRate !== undefined
      ? typedRate
      : common != null
        ? Number(common.toFixed(3))
        : null
  // asked once for each entity, in the first of its assets that needs it
  const waysToAsk = new Map<
    string,
    { key: string; ways: WithholdingEstimate[] }
  >()
  for (const { key, target, pending, withholding } of found) {
    const options = pending
      .map(suggestion => withholdingWays(suggestion, withholding))
      .find(({ length }) => length > 0)
    if (options && !waysToAsk.has(target.entityId)) {
      waysToAsk.set(target.entityId, { key, ways: options })
    }
  }
  const residenceToConfirm =
    !residence &&
    typedRate === undefined &&
    detected &&
    !detected.isFallback &&
    found.some(({ pending, withholding }) =>
      pending.some(
        suggestion =>
          suggestion.withholding.length > 0 &&
          (withholding.last == null || withholding.lastAsEstimated),
      ),
    )
      ? detected.code
      : null

  const finished = found.filter(asset => asset.split || asset.result !== null)
  const searching = finished.length < found.length
  // in a search of several, those with nothing to do are only named
  const shown = several
    ? finished.filter(
        asset =>
          asset.split ||
          asset.pending.length > 0 ||
          asset.touched ||
          (asset.result?.unknown_shares ?? 0) > 0,
      )
    : finished
  const rest = finished.filter(asset => !shown.includes(asset))
  const restWith = (status: ManualDividends["status"]) =>
    rest.filter(asset => asset.result?.status === status)
  const pendingCount = found.reduce(
    (sum, asset) => sum + asset.pending.length,
    0,
  )
  const count = found.reduce((sum, asset) => sum + asset.included.length, 0)
  const canSubmit =
    count > 0 &&
    !searching &&
    !isSaving &&
    found.every(({ included, drafts, withholding }) =>
      included.every(suggestion => {
        const draft = drafts[suggestion.ex_date]
        return (
          !draftProblem(draft) &&
          isRate(withholdingOf(suggestion, draft, withholding).rate)
        )
      }),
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

  const errorMessage = (
    error: unknown,
    target: HoldingTarget,
    text: string,
  ) => {
    const invalid = invalidTradeOf(error)
    return invalid
      ? invalidTradeMessage(
          invalid,
          holdings.errors as Record<string, string>,
          locale,
          value => formatQuantity(value, locale, target.productType),
          unitWords(holdings.units, target.productType),
        )
      : text
  }

  const setSplitDiscarded = async (
    { key, target }: Found,
    split: SplitSuggestion,
    discarded: boolean,
  ) => {
    setIsSaving(true)
    try {
      await discardManualSplit({
        entity_id: target.entityId,
        product_type: target.productType,
        entry_id: target.entryId,
        date: split.date,
        discarded,
      })
      if (!mounted.current) return
      patch(key, () => ({ touched: true }))
      void search(target)
    } catch (error) {
      console.error("Discarding a manual split failed", error)
      showToast(copy.discardError, "error")
    } finally {
      setIsSaving(false)
    }
  }

  const applySplit = async ({ key, target }: Found, split: SplitSuggestion) => {
    setIsSaving(true)
    patch(key, () => ({ error: null }))
    try {
      const response = await applyManualSplit({
        entity_id: target.entityId,
        product_type: target.productType,
        entry_id: target.entryId,
        date: split.date,
        new: split.new,
        old: split.old,
      })
      setHasSaved(true)
      onSplitApplied(target, response)
    } catch (error) {
      console.error("Applying a manual split failed", error)
      patch(key, () => ({
        error: errorMessage(error, target, holdings.splits.error),
      }))
    } finally {
      setIsSaving(false)
    }
  }

  const confirmResidence = async (taxResidenceCountry: string) => {
    setIsSaving(true)
    await saveSettings(
      { general: { ...settings.general, taxResidenceCountry } },
      { silent: true },
    )
    setIsSaving(false)
  }

  const record = async ({ target, drafts, included, withholding }: Found) => {
    const { transactions } = await recordManualDividends({
      entity_id: target.entityId,
      product_type: target.productType,
      entry_id: target.entryId,
      dividends: included.map(suggestion =>
        newDividendOf(suggestion, drafts[suggestion.ex_date], withholding),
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
        patch(asset.key, () => ({
          error: errorMessage(error, asset.target, copy.error),
        }))
      }
    }
    setIsSaving(false)
    if (saved.length > 0) {
      setHasSaved(true)
      onRecorded(saved, changes)
    }
    // the splits left to decide on keep it open, and if it was closed in the
    // meantime another one may be open
    if (mounted.current && !failed && !found.some(({ split }) => split)) {
      onClose()
    }
  }

  const plural = (
    texts: { single: string; plural: string },
    amount: number,
  ): string =>
    amount === 1 ? texts.single : texts.plural.replace("{count}", `${amount}`)
  const names = (list: Found[]) =>
    // the sentence they close has its own full stop
    list
      .map(({ target }) => target.name)
      .join(", ")
      .replace(/\.$/, "")

  const unavailable = (list: Found[], text: string) => (
    <p className="text-sm text-muted-foreground">
      {text}{" "}
      <button
        type="button"
        className="font-medium text-primary hover:underline"
        onClick={() => searchAll(list.map(({ target }) => target))}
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
    const {
      key,
      target,
      split,
      discardedSplits,
      result,
      drafts,
      pending,
      discarded,
      included,
      hasOwnRate,
      withholding,
    } = asset
    const id = `dividends-${index}`
    const words = unitWords(holdings.units, target.productType)
    const source = [
      result?.source && (SOURCE_NAMES[result.source] ?? result.source),
      result?.symbol,
    ].filter(Boolean)
    const totals = dividendTotals(pending, drafts, withholding)
    const question = waysToAsk.get(target.entityId)
    return (
      <section
        key={key}
        className={cn(
          "space-y-2",
          several && "border-b px-6 py-4 sm:rounded-lg sm:border sm:p-4",
          rest.length === 0 && "max-sm:last:border-b-0",
        )}
        data-testid={id}
      >
        <div className="flex items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3">
            {pending.length > 0 && (
              <Checkbox
                checked={
                  included.length === pending.length ||
                  (included.length > 0 && "indeterminate")
                }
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
            {several && (
              <HoldingLogo target={target} className="hidden sm:flex" />
            )}
            <div className="min-w-0">
              {several && (
                <div className="flex items-center gap-1.5 text-sm font-semibold">
                  <HoldingLogo
                    target={target}
                    size="sm"
                    className="sm:hidden"
                  />
                  <span className="truncate">{target.name}</span>
                </div>
              )}
              <p className="text-xs text-muted-foreground">
                {[
                  several && target.entityName,
                  ...source,
                  result &&
                    result.already_recorded > 0 &&
                    plural(copy.alreadyRecorded, result.already_recorded),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
          </div>
          {several && pending.length > 0 && (
            <span className="shrink-0 text-xs text-muted-foreground">
              <span className="max-sm:sr-only">{copy.withholding}</span>{" "}
              <DividendRate
                id={`${id}-rate`}
                name={target.name}
                entityName={target.entityName}
                withholding={commonWithholding(
                  pending.map(suggestion =>
                    withholdingOf(suggestion, undefined, withholding),
                  ),
                )}
                isOwn={hasOwnRate}
                currency={target.currency}
                disabled={isSaving}
                onChange={value => patch(key, () => ({ rate: value }))}
              />
            </span>
          )}
        </div>

        {split && (
          <SplitNotice
            id={`${id}-split`}
            suggestion={split}
            productType={target.productType}
            words={words}
            // the ids of its entity change when it is applied
            disabled={isSaving || searching}
            onApply={() => void applySplit(asset, split)}
            onDiscard={() => void setSplitDiscarded(asset, split, true)}
          />
        )}

        {result && result.unknown_shares > 0 && (
          <div
            className="-mx-6 flex flex-wrap items-center justify-between gap-2 bg-muted/50 px-6 py-3 text-sm sm:mx-0 sm:rounded-md sm:px-3 sm:py-2"
            data-testid={`${id}-unknown`}
          >
            <p className="min-w-48 flex-1">
              {withUnits(plural(copy.unknown, result.unknown_shares), words)}
            </p>
            <button
              type="button"
              className={BADGE_BUTTON_CLASS}
              onClick={() => onCompleteHistory(target)}
              disabled={isSaving || searching}
              data-testid={`${id}-complete-history`}
            >
              <History className="h-3.5 w-3.5" />
              {holdings.actions.history}
            </button>
          </div>
        )}

        {question?.key === key && (
          <WithholdingChoice
            id={`${id}-ways`}
            entityName={target.entityName}
            ways={question.ways}
            way={withholding.way}
            disabled={isSaving}
            onChange={way =>
              setWays(all => ({ ...all, [target.entityId]: way }))
            }
          />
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
                  withholding={withholdingOf(
                    suggestion,
                    drafts[suggestion.ex_date],
                    withholding,
                  )}
                  entityName={target.entityName}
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
                  className="text-right text-xs tabular-nums text-muted-foreground sm:text-sm"
                  data-testid={`${id}-totals`}
                >
                  {(withheld ? copy.totals : copy.totalsGross)
                    .replace("{gross}", formatCurrency(gross, locale, currency))
                    .replace(
                      "{withheld}",
                      formatCurrency(withheld ?? 0, locale, currency),
                    )
                    .replace(
                      "{net}",
                      formatCurrency(gross - (withheld ?? 0), locale, currency),
                    )}
                </p>
              </Sensitive>
            ))}
          </>
        ) : (
          result?.unknown_shares === 0 && renderNothing(asset)
        )}

        <DiscardedSuggestions
          id={`${id}-splits`}
          label={plural(holdings.splits.discarded, discardedSplits.length)}
          disabled={isSaving || searching}
          items={discardedSplits.map(suggestion => ({
            key: suggestion.date,
            text: splitName(suggestion, holdings.splits, locale),
            onRestore: () => void setSplitDiscarded(asset, suggestion, false),
          }))}
        />
        <DiscardedSuggestions
          id={id}
          label={plural(copy.discarded, discarded.length)}
          disabled={isSaving}
          items={discarded.map(suggestion => ({
            key: suggestion.ex_date,
            text: (
              <>
                {formatDate(suggestion.date, locale)}
                {" · "}
                <Sensitive>
                  {formatCurrency(
                    suggestion.amount,
                    locale,
                    suggestion.currency,
                  )}
                </Sensitive>
              </>
            ),
            onRestore: () => void setDiscarded(asset, suggestion, false),
          }))}
        />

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
        <div className="flex min-w-0 items-center gap-3">
          {only && <HoldingLogo target={only} className="hidden sm:flex" />}
          <div className="min-w-0 space-y-1">
            <CardTitle className="flex items-center gap-2 text-xl">
              {only && (
                <HoldingLogo target={only} size="sm" className="sm:hidden" />
              )}
              {texts.title}
            </CardTitle>
            <p className="text-sm text-muted-foreground">
              {only
                ? texts.description.replace("{name}", only.name)
                : texts.descriptionSeveral}
            </p>
          </div>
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
              ? texts.searchingSeveral
                  .replace("{done}", `${finished.length}`)
                  .replace("{total}", `${found.length}`)
              : texts.searching}
          </p>
        )}
        {pendingCount > 0 && (
          <div className="flex items-center justify-between gap-4">
            <div className="min-w-0 space-y-0.5">
              <Label htmlFor="dividends-rate">{copy.withholding}</Label>
              {pendingCount > 1 && (
                <p className="text-xs text-muted-foreground">
                  {copy.withholdingHint}
                </p>
              )}
            </div>
            <div className="w-24 shrink-0">
              <DecimalInput
                id="dividends-rate"
                data-testid="dividends-rate"
                className={cn(
                  !isRate(generalRate) && "border-red-600 dark:border-red-400",
                )}
                value={generalRate}
                placeholder={
                  typedRate === undefined && common === undefined
                    ? copy.withholdingVaries
                    : undefined
                }
                suffix="%"
                aria-invalid={!isRate(generalRate)}
                disabled={isSaving}
                onValueChange={value => setTypedRate(value ?? undefined)}
              />
            </div>
          </div>
        )}
        {residenceToConfirm && (
          <div
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm"
            data-testid="dividends-residence"
          >
            <p className="min-w-48 flex-1 text-muted-foreground">
              {copy.confirmResidence.replace(
                "{country}",
                countryName(residenceToConfirm),
              )}
            </p>
            <button
              type="button"
              className={BADGE_BUTTON_CLASS}
              onClick={() => void confirmResidence(residenceToConfirm)}
              disabled={isSaving}
              data-testid="dividends-residence-confirm"
            >
              {t.common.confirm}
            </button>
          </div>
        )}
        {shown.length > 0 && (
          <div
            className={cn(
              several && "-mx-6 border-t sm:mx-0 sm:space-y-4 sm:border-t-0",
            )}
          >
            {shown.map(asset => renderAsset(asset, found.indexOf(asset)))}
          </div>
        )}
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
        <Button
          variant="outline"
          onClick={onClose}
          disabled={isSaving}
          data-testid="dividends-close"
        >
          {hasSaved ? t.common.close : t.common.cancel}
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
