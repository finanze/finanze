import { useEffect, useId, useRef, useState } from "react"
import { Sparkles, X } from "lucide-react"

import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
} from "@/components/manual/ManualDialog"
import { SELECT_CLASS } from "@/components/labels/RuleConditionGroupFields"
import { Button } from "@/components/ui/Button"
import { Collapse } from "@/components/ui/Collapse"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import {
  useExposureSuggestions,
  type ExposureSuggestionItem,
} from "@/context/ExposureSuggestionsContext"
import { useInstrumentExposure } from "@/context/InstrumentExposureContext"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import { useI18n } from "@/i18n"
import { formatPercentage } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import {
  OTHER_ASSETS,
  type AIExposureOrigin,
  type ExposureCode,
  type ExposureDimension,
  type ExposureHolding,
  type InstrumentExposure,
  type SetInstrumentExposureRequest,
} from "@/types/instrumentExposure"
import {
  DIMENSIONS,
  SHARE_CODES,
  exposureOf,
  isChosen,
  roundedWeights,
} from "@/utils/instrumentExposure"
import { AIFillPanel } from "./AIFillPanel"
import { AIOrigin } from "./AIOrigin"
import { kindLabel, sourceText } from "./exposureText"
import { ExposureMark } from "./ExposureMark"
import { RegionCountries } from "./RegionCountries"
import { HoldingLogo } from "./HoldingLogo"
import { UpdateButton } from "./UpdateButton"

interface Row {
  code: ExposureCode
  text: string
}

interface Change {
  rows: Row[]
  /** When it is what an AI proposes, as it was. */
  ai?: AIExposureOrigin
}

const rowsOf = (exposure: InstrumentExposure | null): Row[] =>
  roundedWeights(exposure?.weights ?? {}).map(([code, weight]) => ({
    code,
    text: String(weight),
  }))

const total = (rows: Row[]) =>
  Math.round(
    rows.reduce((sum, { text }) => sum + (Number(text) || 0), 0) * 100,
  ) / 100

/** The options by name, with what is not in shares apart. */
function CodeOptions({
  dimension,
  except,
}: {
  dimension: ExposureDimension
  except: Row[]
}) {
  const { t, locale } = useI18n()
  const options = (codes: readonly ExposureCode[]) =>
    codes
      .filter(code => !except.some(row => row.code === code))
      .sort((a, b) =>
        t.exposure.codes[a].localeCompare(t.exposure.codes[b], locale),
      )
      .map(code => (
        <option key={code} value={code}>
          {t.exposure.codes[code]}
        </option>
      ))

  return (
    <>
      {options(SHARE_CODES[dimension])}
      <optgroup label={t.exposure.editor.otherAssets}>
        {options(OTHER_ASSETS)}
      </optgroup>
    </>
  )
}

interface FieldProps {
  dimension: ExposureDimension
  exposure: InstrumentExposure | null
  rows: Row[]
  touched: boolean
  proposal?: AIExposureOrigin
  onChange: (rows: Row[]) => void
}

/** Where what it shows comes from. */
function Origin({
  exposure,
  touched,
  proposal,
}: Pick<FieldProps, "exposure" | "touched" | "proposal">) {
  const { t, locale } = useI18n()
  const origin = touched ? proposal : exposure?.ai
  const text = touched
    ? proposal && t.exposure.ai.proposedBy.replace("{model}", proposal.model)
    : exposure && sourceText(t, locale, exposure)

  return (
    <>
      {text && <p className="text-xs text-muted-foreground">{text}</p>}
      {origin && <AIOrigin origin={origin} />}
    </>
  )
}

/** A company is in one region and one sector. */
function SingleField({
  dimension,
  exposure,
  rows,
  touched,
  proposal,
  onChange,
}: FieldProps) {
  const { t } = useI18n()
  const id = useId()
  const isKnown = exposure !== null || rows.length > 0

  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>
        {dimension === "REGION" ? t.exposure.region : t.exposure.sector}
      </Label>
      <select
        id={id}
        className={SELECT_CLASS}
        value={rows[0]?.code ?? ""}
        onChange={event =>
          onChange(
            event.target.value
              ? [{ code: event.target.value as ExposureCode, text: "100" }]
              : [],
          )
        }
      >
        <option value="">
          {isKnown ? t.exposure.editor.automatic : t.exposure.codes.UNKNOWN}
        </option>
        <CodeOptions dimension={dimension} except={[]} />
      </select>
      {rows.length > 0 && <RegionCountries code={rows[0].code} />}
      <Origin exposure={exposure} touched={touched} proposal={proposal} />
    </div>
  )
}

function WeightsField({
  dimension,
  exposure,
  rows,
  touched,
  proposal,
  onChange,
}: FieldProps) {
  const { t, locale } = useI18n()
  const copy = t.exposure.editor
  const sum = total(rows)
  const left = Math.round((100 - sum) * 100) / 100
  const canGoBack = isChosen(exposure)

  return (
    <div className="space-y-3">
      <div className="flex min-h-8 items-center justify-between gap-2 text-xs text-muted-foreground">
        <div className="min-w-0 space-y-1">
          {touched && rows.length === 0 && canGoBack && copy.automaticHint}
          <Origin exposure={exposure} touched={touched} proposal={proposal} />
        </div>
        {canGoBack && rows.length > 0 && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-8 shrink-0 px-2 text-xs"
            onClick={() => onChange([])}
          >
            {copy.backToAutomatic}
          </Button>
        )}
      </div>
      {rows.length > 0 && (
        <ul className="space-y-2">
          {rows.map((row, index) => {
            const name = t.exposure.codes[row.code]
            return (
              <li key={row.code} className="flex items-center gap-2">
                <ExposureMark
                  code={row.code}
                  dimension={dimension}
                  percentage={total([row])}
                />
                <span className="min-w-0 flex-1 truncate text-sm">{name}</span>
                <DecimalInput
                  value={row.text}
                  onStringChange={text =>
                    onChange(
                      rows.map((other, i) =>
                        i === index ? { ...other, text } : other,
                      ),
                    )
                  }
                  suffix="%"
                  aria-label={name}
                  placeholder="0"
                  autoComplete="off"
                  className="h-9 w-24 text-right"
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8 shrink-0"
                  aria-label={copy.remove.replace("{name}", name)}
                  onClick={() => onChange(rows.filter((_, i) => i !== index))}
                >
                  <X className="h-4 w-4" />
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      <select
        className={cn(SELECT_CLASS, "text-muted-foreground")}
        aria-label={copy.add[dimension]}
        value=""
        onChange={event =>
          onChange([
            ...rows,
            {
              code: event.target.value as ExposureCode,
              text: left > 0 ? String(left) : "",
            },
          ])
        }
      >
        <option value="">{copy.add[dimension]}</option>
        <CodeOptions dimension={dimension} except={rows} />
      </select>
      {rows.length > 0 &&
        (left < 0 ? (
          <p role="alert" className="text-xs text-destructive">
            {copy.tooMuch.replace(
              "{percentage}",
              formatPercentage(sum, locale),
            )}
          </p>
        ) : (
          <p className="text-xs text-muted-foreground">
            {copy.total.replace("{percentage}", formatPercentage(sum, locale))}
            {left > 0 &&
              ` · ${copy.unknown.replace("{percentage}", formatPercentage(left, locale))}`}
          </p>
        ))}
    </div>
  )
}

/** Looks for its data again, without touching what the user is changing. */
function UpdateData({
  holding,
  disabled,
  proposed,
  isFilling,
  onFill,
}: {
  holding: ExposureHolding
  disabled: boolean
  /** What the AI answered. */
  proposed: string | null
  isFilling: boolean
  onFill: () => void
}) {
  const { t } = useI18n()
  const copy = t.exposure.update
  const { canUpdate, updateOne } = useInstrumentExposure()
  const [isUpdating, setIsUpdating] = useState(false)
  const [outcome, setOutcome] = useState<string | null>(null)

  const update = async () => {
    setIsUpdating(true)
    setOutcome(null)
    try {
      const { updated, unanswered } = await updateOne(holding.key)
      const isManual = DIMENSIONS.some(
        dimension => exposureOf(holding, dimension)?.manual,
      )
      const parts = [
        updated > 0 && copy.updated,
        unanswered > 0 && copy.unanswered,
        updated > 0 && unanswered === 0 && isManual && copy.kept,
      ]
      setOutcome(parts.filter(Boolean).join(". ") || copy.nothingNew)
    } catch {
      setOutcome(copy.error)
    } finally {
      setIsUpdating(false)
    }
  }

  return (
    <div className="space-y-3">
      <p role="status" className="text-xs text-muted-foreground">
        {outcome ??
          proposed ??
          [t.exposure.editor.scope, !holding.code && copy.noCode]
            .filter(Boolean)
            .join(" ")}
      </p>
      <div className="flex flex-wrap gap-2">
        {holding.code && (
          <UpdateButton
            label={copy.one}
            isUpdating={isUpdating}
            disabled={disabled || !canUpdate}
            onClick={() => void update()}
          />
        )}
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled}
          aria-expanded={isFilling}
          onClick={() => {
            setOutcome(null)
            onFill()
          }}
          data-testid="exposure-ai-fill"
        >
          <Sparkles className="mr-2 h-4 w-4 text-violet-500" />
          {t.exposure.ai.fill}
        </Button>
      </div>
    </div>
  )
}

interface ExposureEditorProps {
  holding: ExposureHolding
  initialDimension?: ExposureDimension
  onClose: () => void
}

/** Where an investment counts in the charts, by region and by sector. */
export function ExposureEditor({
  holding,
  initialDimension = "REGION",
  onClose,
}: ExposureEditorProps) {
  const { t } = useI18n()
  const { saveExposures } = useInstrumentExposure()
  const [shown, setShown] = useState(initialDimension)
  const [changes, setChanges] = useState<
    Partial<Record<ExposureDimension, Change>>
  >({})
  const [isFilling, setIsFilling] = useState(false)
  const [proposed, setProposed] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  useModalBackLock(isSaving)

  const isStock = holding.kind === "STOCK"
  const changed = Object.entries(changes) as [ExposureDimension, Change][]
  const canSave =
    !isSaving &&
    changed.length > 0 &&
    changed.every(([, { rows }]) => total(rows) <= 100)

  const field = (dimension: ExposureDimension): FieldProps => {
    const exposure = exposureOf(holding, dimension)
    return {
      dimension,
      exposure,
      rows: changes[dimension]?.rows ?? rowsOf(exposure),
      touched: dimension in changes,
      proposal: changes[dimension]?.ai,
      onChange: rows =>
        setChanges(current => ({ ...current, [dimension]: { rows } })),
    }
  }

  const propose = ({
    suggestion,
    dimensions,
    options,
  }: ExposureSuggestionItem) => {
    if (!suggestion) return
    const copy = t.exposure.ai
    const found = dimensions.filter(
      dimension => exposureOf(suggestion, dimension)?.ai,
    )
    setChanges(current => {
      const next = { ...current }
      for (const dimension of found) {
        const exposure = exposureOf(suggestion, dimension)
        next[dimension] = {
          rows: rowsOf(exposure),
          ai: exposure?.ai ?? undefined,
        }
      }
      return next
    })
    if (found.length > 0 && !found.includes(shown)) setShown(found[0])
    setIsFilling(false)
    setProposed(
      [
        found.length === 0
          ? copy.nothingFound
          : found.length === dimensions.length
            ? copy.proposed
            : copy.proposedOnly[found[0]],
        options.webSearch && !suggestion.web_searched && copy.withoutWeb,
      ]
        .filter(Boolean)
        .join(" "),
    )
  }

  // What is asked from here is shown here. If it is closed before, the answer
  // waits to be reviewed
  const { items, remove, unwatch } = useExposureSuggestions()
  const asked = items.find(
    ({ isWatched, holding: { key } }) => isWatched && key === holding.key,
  )
  useEffect(() => () => unwatch(holding.key), [holding.key, unwatch])
  const proposeRef = useRef(propose)
  proposeRef.current = propose
  useEffect(() => {
    if (asked?.status !== "done") return
    remove([asked.id])
    proposeRef.current(asked)
  }, [asked, remove])

  const save = async () => {
    const requests: SetInstrumentExposureRequest[] = []
    for (const [dimension, { rows, ai }] of changed) {
      const weights = Object.fromEntries(
        rows
          .map(({ code, text }) => [code, Number(text) || 0] as const)
          .filter(([, weight]) => weight > 0),
      )
      const isEmpty = Object.keys(weights).length === 0
      if (isEmpty && !isChosen(exposureOf(holding, dimension))) continue
      requests.push({
        key: holding.key,
        dimension,
        weights: isEmpty ? null : weights,
        ...(ai && { ai }),
      })
    }

    setIsSaving(true)
    setFailed(false)
    try {
      if (requests.length > 0) await saveExposures(requests)
      onClose()
    } catch (error) {
      console.error("Error saving the exposure of an instrument:", error)
      setFailed(true)
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="exposure-editor">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0 pb-4">
        <div className="flex min-w-0 items-center gap-3">
          <HoldingLogo holding={holding} />
          <div className="min-w-0 space-y-1">
            <CardTitle className="truncate text-lg leading-tight">
              {holding.name}
            </CardTitle>
            <p className="truncate text-xs text-muted-foreground">
              {[kindLabel(t, holding), holding.code ?? holding.ticker]
                .filter(Boolean)
                .join(" · ")}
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
        <div>
          <UpdateData
            holding={holding}
            disabled={isSaving}
            proposed={proposed}
            isFilling={isFilling}
            onFill={() => setIsFilling(current => !current)}
          />
          <div className="-mx-6 sm:mx-0">
            <Collapse open={isFilling}>
              <AIFillPanel holding={holding} item={asked} onLeave={onClose} />
            </Collapse>
          </div>
        </div>
        {isStock ? (
          DIMENSIONS.map(dimension => (
            <SingleField key={dimension} {...field(dimension)} />
          ))
        ) : (
          <>
            <div
              role="tablist"
              aria-label={t.exposure.title}
              className="grid grid-cols-2 gap-0.5 rounded-md bg-muted p-0.5"
            >
              {DIMENSIONS.map(dimension => (
                <button
                  key={dimension}
                  type="button"
                  role="tab"
                  aria-selected={shown === dimension}
                  onClick={() => setShown(dimension)}
                  className={cn(
                    "rounded px-2 py-1.5 text-sm font-medium transition-colors",
                    shown === dimension
                      ? "bg-background text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {dimension === "REGION"
                    ? t.exposure.region
                    : t.exposure.sector}
                </button>
              ))}
            </div>
            <WeightsField key={shown} {...field(shown)} />
          </>
        )}
        {failed && (
          <p role="alert" className="text-sm text-destructive">
            {t.exposure.editor.saveError}
          </p>
        )}
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={onClose} disabled={isSaving}>
          {t.common.cancel}
        </Button>
        <Button onClick={save} disabled={!canSave} data-testid="exposure-save">
          {t.common.save}
        </Button>
      </CardFooter>
    </Card>
  )
}
