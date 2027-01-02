import { useEffect, useMemo, useRef, useState } from "react"
import {
  Check,
  ChevronDown,
  CircleAlert,
  Clock3,
  Search,
  Sparkles,
  X,
} from "lucide-react"

import { ExternalSuggestionsSurface } from "@/components/labels/ExternalSuggestionsSurface"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
} from "@/components/manual/ManualDialog"
import { Button } from "@/components/ui/Button"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Checkbox } from "@/components/ui/Checkbox"
import { Input } from "@/components/ui/Input"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import {
  useExposureSuggestions,
  type ExposureSuggestionItem,
} from "@/context/ExposureSuggestionsContext"
import { useInstrumentExposure } from "@/context/InstrumentExposureContext"
import { useAIModelOptions } from "@/hooks/useAIModelOptions"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import { useI18n } from "@/i18n"
import { formatPercentage } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { AITask } from "@/types/ai"
import type {
  ExposureDimension,
  ExposureHolding,
  InstrumentExposure,
} from "@/types/instrumentExposure"
import {
  DIMENSIONS,
  exposureOf,
  holdingMatches,
  incompleteDimensions,
  roundedWeights,
} from "@/utils/instrumentExposure"
import {
  AI_FILL_SURFACE_CLASS,
  AIFillForm,
  DEFAULT_AI_FILL,
  candidatesOf,
  suggestionOptions,
} from "./AIFillForm"
import { AIOrigin } from "./AIOrigin"
import { ExposureMark } from "./ExposureMark"
import { partsText, suggestionErrorText, weightsText } from "./exposureText"
import { HoldingLogo } from "./HoldingLogo"

const SEARCH_FROM = 8
const SHOWN_PARTS = 2

interface StepProps {
  onClose: () => void
}

interface Proposal {
  id: string
  item: ExposureSuggestionItem
  dimension: ExposureDimension
  exposure: InstrumentExposure
}

const isPending = ({ status }: ExposureSuggestionItem) =>
  status === "waiting" || status === "asking"

/** What is missing of it, or all of it when there is nothing missing. */
const askedOf = (holding: ExposureHolding): ExposureDimension[] => {
  const incomplete = incompleteDimensions(holding)
  return incomplete.length > 0 ? incomplete : [...DIMENSIONS]
}

function Known({ holding }: { holding: ExposureHolding }) {
  const { t, locale } = useI18n()
  const incomplete = incompleteDimensions(holding)

  return DIMENSIONS.map((dimension, index) => {
    const text = weightsText(t, locale, exposureOf(holding, dimension)?.weights)
    return (
      <span key={dimension}>
        {index > 0 && " · "}
        <span
          className={cn(
            incomplete.includes(dimension) &&
              "text-amber-600 dark:text-amber-400",
          )}
        >
          {text ?? t.exposure.settings.missing[dimension]}
        </span>
      </span>
    )
  })
}

function ChooseStep({
  initialKeys,
  onClose,
}: StepProps & { initialKeys?: string[] }) {
  const { t } = useI18n()
  const copy = t.exposure.ai
  const { ask } = useExposureSuggestions()
  const { holdings } = useInstrumentExposure()
  const models = useAIModelOptions(AITask.INSTRUMENT_DATA)
  const [choice, setChoice] = useState(DEFAULT_AI_FILL)
  const [search, setSearch] = useState("")

  const all = useMemo(() => holdings ?? [], [holdings])
  const incomplete = useMemo(
    () => all.filter(holding => incompleteDimensions(holding).length > 0),
    [all],
  )
  const [onlyIncomplete, setOnlyIncomplete] = useState(incomplete.length > 0)
  const [chosen, setChosen] = useState(
    () => new Set(initialKeys ?? incomplete.map(({ key }) => key)),
  )

  const listed = onlyIncomplete ? incomplete : all
  const shown = listed.filter(holding => holdingMatches(holding, search))
  const shownChosen = shown.filter(({ key }) => chosen.has(key)).length
  const asked = all.filter(({ key }) => chosen.has(key))

  const mark = (keys: string[], isChosen: boolean) =>
    setChosen(current => {
      const next = new Set(current)
      for (const key of keys) {
        if (isChosen) next.add(key)
        else next.delete(key)
      }
      return next
    })

  if (!holdings) {
    return (
      <CardContent className="flex justify-center py-10">
        <LoadingSpinner />
      </CardContent>
    )
  }

  return (
    <>
      <CardContent className={cn("space-y-4 pb-0 sm:pb-6", DIALOG_BODY_CLASS)}>
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            {[true, false].map(value => (
              <button
                key={String(value)}
                type="button"
                aria-pressed={onlyIncomplete === value}
                disabled={value && incomplete.length === 0}
                onClick={() => setOnlyIncomplete(value)}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs font-medium transition-colors disabled:opacity-50",
                  onlyIncomplete === value
                    ? "border-primary bg-primary/10 text-foreground"
                    : "border-border text-muted-foreground hover:text-foreground",
                )}
              >
                {value
                  ? `${copy.incomplete} (${incomplete.length})`
                  : `${copy.all} (${all.length})`}
              </button>
            ))}
          </div>
          {listed.length >= SEARCH_FROM && (
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                type="search"
                value={search}
                onChange={event => setSearch(event.target.value)}
                placeholder={t.exposure.settings.search}
                aria-label={t.exposure.settings.search}
                className="h-9 pl-9"
              />
            </div>
          )}
        </div>
        <div className="sm:space-y-4">
          {shown.length === 0 ? (
            <p className="pb-6 pt-2 text-center text-sm text-muted-foreground sm:pb-2">
              {t.exposure.settings.noMatches}
            </p>
          ) : (
            <div className="-mx-6 border-t border-border/50 sm:border-b">
              <label className="flex cursor-pointer items-center gap-3 bg-muted/30 px-6 py-2 text-xs text-muted-foreground">
                <Checkbox
                  checked={
                    shownChosen === shown.length
                      ? true
                      : shownChosen > 0
                        ? "indeterminate"
                        : false
                  }
                  onCheckedChange={isChosen =>
                    mark(
                      shown.map(({ key }) => key),
                      isChosen,
                    )
                  }
                  aria-label={copy.markAll}
                />
                {copy.markAll}
              </label>
              <ul
                className="max-h-64 divide-y divide-border/50 overflow-y-auto overscroll-contain"
                data-testid="exposure-ai-choices"
              >
                {shown.map(holding => (
                  <li key={holding.key}>
                    <div
                      className="flex cursor-pointer items-center gap-3 px-6 py-2.5 transition-colors hover:bg-muted/50"
                      onClick={() =>
                        mark([holding.key], !chosen.has(holding.key))
                      }
                    >
                      <span
                        className="flex"
                        onClick={event => event.stopPropagation()}
                      >
                        <Checkbox
                          checked={chosen.has(holding.key)}
                          onCheckedChange={isChosen =>
                            mark([holding.key], isChosen)
                          }
                          aria-label={holding.name}
                        />
                      </span>
                      <HoldingLogo holding={holding} size="sm" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">
                          {holding.name}
                        </span>
                        <span className="block truncate text-xs text-muted-foreground">
                          <Known holding={holding} />
                        </span>
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <ExternalSuggestionsSurface
            className={cn(
              "-mx-6 border-b-0 sm:mx-0 sm:border-b",
              AI_FILL_SURFACE_CLASS,
            )}
          >
            <AIFillForm
              models={models}
              value={choice}
              onChange={setChoice}
              sheets={asked.filter(({ has_sheet }) => has_sheet).length}
              onLeave={onClose}
            />
          </ExternalSuggestionsSurface>
        </div>
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={onClose}>
          {t.common.cancel}
        </Button>
        <Button
          disabled={
            candidatesOf(choice, models).length === 0 || asked.length === 0
          }
          onClick={() =>
            ask(
              asked.map(holding => ({
                holding,
                dimensions: askedOf(holding),
              })),
              suggestionOptions(choice),
            )
          }
          data-testid="exposure-ai-ask"
        >
          <Sparkles className="mr-2 h-4 w-4" />
          {copy.askFor.replace("{count}", String(asked.length))}
        </Button>
      </CardFooter>
    </>
  )
}

const STATUS_ICONS = {
  waiting: <Clock3 className="h-4 w-4 text-muted-foreground" />,
  asking: <LoadingSpinner size="sm" className="h-4 w-4" />,
  done: <Check className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />,
  failed: <CircleAlert className="h-4 w-4 text-destructive" />,
}

function ProgressStep({
  items,
  onClose,
}: StepProps & { items: ExposureSuggestionItem[] }) {
  const { t } = useI18n()
  const copy = t.exposure.ai
  const { stop } = useExposureSuggestions()
  const ready = items.filter(item => !isPending(item)).length

  return (
    <>
      <CardContent className={cn("space-y-4", DIALOG_BODY_CLASS)}>
        <div className="space-y-2">
          <p role="status" className="text-sm">
            {copy.progress
              .replace("{ready}", String(ready))
              .replace("{count}", String(items.length))}
          </p>
          <div className="h-1.5 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-violet-500 transition-[width] duration-500"
              style={{ width: `${(ready / items.length) * 100}%` }}
            />
          </div>
        </div>
        <ul className="-mx-6 divide-y divide-border/50 border-y border-border/50">
          {items.map(({ id, holding, status }) => (
            <li key={id} className="flex items-center gap-3 px-6 py-2.5">
              <HoldingLogo holding={holding} size="sm" />
              <span className="min-w-0 flex-1 truncate text-sm">
                {holding.name}
              </span>
              <span
                className="shrink-0"
                role="img"
                aria-label={copy.status[status]}
                title={copy.status[status]}
              >
                {STATUS_ICONS[status]}
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={stop}>
          {copy.stop}
        </Button>
        <Button onClick={onClose}>{t.common.continueInBackground}</Button>
      </CardFooter>
    </>
  )
}

function ProposalRow({
  proposal: { item, dimension, exposure },
  current,
  isChosen,
  onChosenChange,
}: {
  proposal: Proposal
  /** What there is now, which it would replace. */
  current: InstrumentExposure | null
  isChosen: boolean
  onChosenChange: (isChosen: boolean) => void
}) {
  const { t, locale } = useI18n()
  const copy = t.exposure.ai
  const [isOpen, setIsOpen] = useState(false)
  const name = `${item.holding.name} · ${dimension === "REGION" ? t.exposure.region : t.exposure.sector}`

  return (
    <li className="px-6 py-3">
      <div className="flex items-start gap-3">
        <Checkbox
          checked={isChosen}
          onCheckedChange={onChosenChange}
          aria-label={name}
          className="mt-0.5"
        />
        <div className="min-w-0 flex-1 space-y-1">
          <button
            type="button"
            aria-expanded={isOpen}
            onClick={() => setIsOpen(open => !open)}
            className="flex w-full items-start gap-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="min-w-0 flex-1">
              <span className="block break-words text-sm font-medium">
                {name}
              </span>
              {!isOpen && (
                <span className="block text-xs text-muted-foreground">
                  {partsText(t, locale, exposure.weights, SHOWN_PARTS)}
                </span>
              )}
            </span>
            <ChevronDown
              className={cn(
                "mt-0.5 h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-200",
                isOpen && "rotate-180",
              )}
            />
          </button>
          {isOpen && (
            <ul className="space-y-1 py-1">
              {roundedWeights(exposure.weights).map(([code, weight]) => (
                <li key={code} className="flex items-center gap-2 text-xs">
                  <ExposureMark
                    code={code}
                    dimension={dimension}
                    percentage={weight}
                    className="h-3.5 w-3.5"
                  />
                  <span className="min-w-0 flex-1 truncate">
                    {t.exposure.codes[code]}
                  </span>
                  <span className="tabular-nums">
                    {formatPercentage(weight, locale)}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {exposure.ai && <AIOrigin origin={exposure.ai} />}
          {current && (
            <p className="text-xs text-muted-foreground">
              {copy.now.replace(
                "{weights}",
                partsText(t, locale, current.weights, SHOWN_PARTS),
              )}
            </p>
          )}
        </div>
      </div>
    </li>
  )
}

function ReviewStep({
  items,
  onBack,
  onClose,
}: StepProps & { items: ExposureSuggestionItem[]; onBack: () => void }) {
  const { t } = useI18n()
  const copy = t.exposure.ai
  const { retry, remove } = useExposureSuggestions()
  const { byKey, saveExposures } = useInstrumentExposure()
  const [isSaving, setIsSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  useModalBackLock(isSaving)

  // They are left once the dialog has gone, not to see it change meanwhile
  const handled = useRef<number[]>([])
  useEffect(() => () => remove(handled.current), [remove])
  const leave = () => {
    handled.current = items.map(({ id }) => id)
    onClose()
  }

  const { proposals, missing } = useMemo(() => {
    const proposals: Proposal[] = []
    const missing: { item: ExposureSuggestionItem; text: string }[] = []
    for (const item of items) {
      if (!item.suggestion) {
        missing.push({ item, text: suggestionErrorText(t, item.error ?? {}) })
        continue
      }
      const unknown: ExposureDimension[] = []
      for (const dimension of item.dimensions) {
        const exposure = exposureOf(item.suggestion, dimension)
        if (exposure) {
          proposals.push({
            id: `${item.id}-${dimension}`,
            item,
            dimension,
            exposure,
          })
        } else unknown.push(dimension)
      }
      if (unknown.length > 0) {
        missing.push({
          item,
          text:
            unknown.length === item.dimensions.length
              ? copy.nothingFound
              : t.exposure.settings.missing[unknown[0]],
        })
      }
    }
    return { proposals, missing }
  }, [items, t, copy])

  const isEstimate = ({ exposure }: Proposal) =>
    exposure.ai?.basis === "ESTIMATE"
  const published = proposals.filter(proposal => !isEstimate(proposal))
  const estimated = proposals.filter(isEstimate)
  const [chosen, setChosen] = useState(
    () => new Set(published.map(({ id }) => id)),
  )
  const mark = (ids: string[], isChosen: boolean) =>
    setChosen(current => {
      const next = new Set(current)
      for (const id of ids) {
        if (isChosen) next.add(id)
        else next.delete(id)
      }
      return next
    })
  const accepted = proposals.filter(({ id }) => chosen.has(id))
  const withoutWeb = items.some(
    ({ options, suggestion }) =>
      options.webSearch && suggestion && !suggestion.web_searched,
  )

  const save = async () => {
    setIsSaving(true)
    setFailed(false)
    try {
      await saveExposures(
        accepted.map(({ item, dimension, exposure }) => ({
          key: item.holding.key,
          dimension,
          weights: exposure.weights,
          ai: exposure.ai ?? undefined,
        })),
      )
      leave()
    } catch (error) {
      console.error("Error saving what an AI proposed:", error)
      setFailed(true)
    } finally {
      setIsSaving(false)
    }
  }

  const section = (title: string, rows: Proposal[], hint?: string) =>
    rows.length > 0 && (
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-semibold">{`${title} (${rows.length})`}</h3>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-8 px-2 text-xs"
            onClick={() =>
              mark(
                rows.map(({ id }) => id),
                !rows.every(({ id }) => chosen.has(id)),
              )
            }
          >
            {rows.every(({ id }) => chosen.has(id))
              ? copy.unmarkAll
              : copy.markAll}
          </Button>
        </div>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
        <ul className="-mx-6 divide-y divide-border/50 border-y border-border/50">
          {rows.map(proposal => (
            <ProposalRow
              key={proposal.id}
              proposal={proposal}
              current={exposureOf(
                byKey.get(proposal.item.holding.key),
                proposal.dimension,
              )}
              isChosen={chosen.has(proposal.id)}
              onChosenChange={isChosen => mark([proposal.id], isChosen)}
            />
          ))}
        </ul>
      </section>
    )

  return (
    <>
      <CardContent
        className={cn("space-y-5", DIALOG_BODY_CLASS)}
        data-testid="exposure-ai-proposals"
      >
        {withoutWeb && (
          <p className="text-xs text-amber-700 dark:text-amber-300">
            {copy.withoutWeb}
          </p>
        )}
        {section(copy.published, published)}
        {section(copy.estimated, estimated, copy.estimatedHint)}
        {missing.length > 0 && (
          <section className="space-y-2">
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-sm font-semibold">
                {`${copy.noResult} (${missing.length})`}
              </h3>
              {items.some(({ status }) => status === "failed") && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-8"
                  onClick={retry}
                >
                  {t.common.retry}
                </Button>
              )}
            </div>
            <ul className="-mx-6 divide-y divide-border/50 border-y border-border/50">
              {missing.map(({ item, text }) => (
                <li key={item.id} className="px-6 py-2.5">
                  <p className="truncate text-sm font-medium">
                    {item.holding.name}
                  </p>
                  <p className="text-xs text-muted-foreground">{text}</p>
                </li>
              ))}
            </ul>
          </section>
        )}
        {failed && (
          <p role="alert" className="text-sm text-destructive">
            {t.exposure.editor.saveError}
          </p>
        )}
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        {proposals.length > 0 ? (
          <>
            <Button variant="outline" onClick={leave} disabled={isSaving}>
              {t.common.discard}
            </Button>
            <Button
              onClick={() => void save()}
              disabled={isSaving || accepted.length === 0}
              data-testid="exposure-ai-save"
            >
              {copy.saveChosen.replace("{count}", String(accepted.length))}
            </Button>
          </>
        ) : (
          <Button variant="outline" onClick={onBack}>
            {t.common.back}
          </Button>
        )}
      </CardFooter>
    </>
  )
}

/** Fills in many investments with an AI: which ones, how it goes, and what to
 * keep of its answers. */
export function AIFillDialog({
  initialKeys,
  onClose,
}: StepProps & { initialKeys?: string[] }) {
  const { t } = useI18n()
  const copy = t.exposure.ai
  const { items: all, remove } = useExposureSuggestions()
  const [keys, setKeys] = useState(initialKeys)
  const items = all.filter(({ isWatched }) => !isWatched)
  const hasProposals = items.some(
    ({ suggestion }) => suggestion?.region || suggestion?.sector,
  )
  const step =
    items.length === 0
      ? "choose"
      : items.some(isPending)
        ? "progress"
        : "review"

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="exposure-ai-dialog">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0 pb-4">
        <div className="min-w-0 space-y-1">
          <CardTitle className="flex items-center gap-2 text-lg leading-tight">
            <Sparkles className="h-5 w-5 shrink-0 text-violet-500" />
            {step === "review" && hasProposals ? copy.reviewTitle : copy.fill}
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            {step === "choose" && copy.descriptions.choose}
            {step === "progress" && copy.askingHint}
            {step === "review" &&
              (hasProposals ? copy.descriptions.review : copy.allFailed)}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="shrink-0"
          onClick={onClose}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      {step === "choose" && <ChooseStep initialKeys={keys} onClose={onClose} />}
      {step === "progress" && <ProgressStep items={items} onClose={onClose} />}
      {step === "review" && (
        <ReviewStep
          items={items}
          onBack={() => {
            setKeys(items.map(({ holding }) => holding.key))
            remove(items.map(({ id }) => id))
          }}
          onClose={onClose}
        />
      )}
    </Card>
  )
}
