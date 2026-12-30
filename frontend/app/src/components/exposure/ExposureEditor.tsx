import { useId, useState } from "react"
import { X } from "lucide-react"

import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
} from "@/components/manual/ManualDialog"
import { SELECT_CLASS } from "@/components/labels/RuleConditionGroupFields"
import { Button } from "@/components/ui/Button"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { useInstrumentExposure } from "@/context/InstrumentExposureContext"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import { useI18n } from "@/i18n"
import { formatPercentage } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import {
  OTHER_ASSETS,
  type ExposureCode,
  type ExposureDimension,
  type ExposureHolding,
  type InstrumentExposure,
  type SetInstrumentExposureRequest,
} from "@/types/instrumentExposure"
import {
  SHARE_CODES,
  exposureOf,
  roundedWeights,
} from "@/utils/instrumentExposure"
import { kindLabel, sourceText } from "./exposureText"
import { ExposureMark } from "./ExposureMark"
import { RegionCountries } from "./RegionCountries"
import { HoldingLogo } from "./HoldingLogo"
import { UpdateButton } from "./UpdateButton"

interface Row {
  code: ExposureCode
  text: string
}

const DIMENSIONS: ExposureDimension[] = ["REGION", "SECTOR"]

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
  onChange: (rows: Row[]) => void
}

/** A company is in one region and one sector. */
function SingleField({
  dimension,
  exposure,
  rows,
  touched,
  onChange,
}: FieldProps) {
  const { t, locale } = useI18n()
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
      {!touched && exposure && (
        <p className="text-xs text-muted-foreground">
          {sourceText(t, locale, exposure)}
        </p>
      )}
    </div>
  )
}

function WeightsField({
  dimension,
  exposure,
  rows,
  touched,
  onChange,
}: FieldProps) {
  const { t, locale } = useI18n()
  const copy = t.exposure.editor
  const sum = total(rows)
  const left = Math.round((100 - sum) * 100) / 100
  const isManual = exposure?.source === "MANUAL"

  return (
    <div className="space-y-3">
      <div className="flex min-h-8 items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>
          {touched
            ? rows.length === 0 && isManual && copy.automaticHint
            : exposure && sourceText(t, locale, exposure)}
        </span>
        {isManual && rows.length > 0 && (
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
}: {
  holding: ExposureHolding
  disabled: boolean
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
        dimension => exposureOf(holding, dimension)?.source === "MANUAL",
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
    <div className="flex items-center justify-between gap-3">
      <p role="status" className="text-xs text-muted-foreground">
        {outcome ??
          [t.exposure.editor.scope, !holding.code && copy.noCode]
            .filter(Boolean)
            .join(" ")}
      </p>
      {holding.code && (
        <UpdateButton
          label={copy.one}
          isUpdating={isUpdating}
          disabled={disabled || !canUpdate}
          onClick={() => void update()}
        />
      )}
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
    Partial<Record<ExposureDimension, Row[]>>
  >({})
  const [isSaving, setIsSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  useModalBackLock(isSaving)

  const isStock = holding.kind === "STOCK"
  const changed = Object.entries(changes) as [ExposureDimension, Row[]][]
  const canSave =
    !isSaving &&
    changed.length > 0 &&
    changed.every(([, rows]) => total(rows) <= 100)

  const field = (dimension: ExposureDimension): FieldProps => {
    const exposure = exposureOf(holding, dimension)
    return {
      dimension,
      exposure,
      rows: changes[dimension] ?? rowsOf(exposure),
      touched: dimension in changes,
      onChange: rows =>
        setChanges(current => ({ ...current, [dimension]: rows })),
    }
  }

  const save = async () => {
    const requests: SetInstrumentExposureRequest[] = []
    for (const [dimension, rows] of changed) {
      const weights = Object.fromEntries(
        rows
          .map(({ code, text }) => [code, Number(text) || 0] as const)
          .filter(([, weight]) => weight > 0),
      )
      const isEmpty = Object.keys(weights).length === 0
      const isManual = exposureOf(holding, dimension)?.source === "MANUAL"
      if (isEmpty && !isManual) continue
      requests.push({
        key: holding.key,
        dimension,
        weights: isEmpty ? null : weights,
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
        <UpdateData holding={holding} disabled={isSaving} />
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
