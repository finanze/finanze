import { useEffect, useRef, useState } from "react"
import { Input } from "@/components/ui/Input"
import { cn } from "@/lib/utils"
import { normalizeDecimalText } from "@/utils/decimalText"

const PATTERN = /^-?\d*\.?\d*$/
const PATTERN_POSITIVE = /^\d*\.?\d*$/

interface DecimalInputBaseProps extends Omit<
  React.ComponentProps<typeof Input>,
  "type" | "onChange" | "value" | "prefix"
> {
  allowNegative?: boolean
  prefix?: React.ReactNode
  suffix?: React.ReactNode
}

interface DecimalInputNumericProps extends DecimalInputBaseProps {
  value: number | string | null | undefined
  onValueChange: (value: number | null) => void
  onStringChange?: never
}

interface DecimalInputStringProps extends DecimalInputBaseProps {
  value: string
  onStringChange: (value: string) => void
  onValueChange?: never
}

export type DecimalInputProps =
  DecimalInputNumericProps | DecimalInputStringProps

const PLAIN = new Intl.NumberFormat("en-US", {
  useGrouping: false,
  maximumSignificantDigits: 12,
})

const fmt = (v: number | string | null | undefined) => {
  if (v == null || v === "") return ""
  if (typeof v === "number") {
    const text = String(parseFloat(v.toPrecision(12)))
    return text.includes("e") ? PLAIN.format(v) : text
  }
  return String(v)
}

const isValid = (raw: string, allowNegative: boolean) => {
  if (raw === "") return true
  return (allowNegative ? PATTERN : PATTERN_POSITIVE).test(raw)
}

const isKeystroke = ({ inputType, data }: InputEvent) =>
  (inputType === "insertText" || inputType === "insertCompositionText") &&
  (data ?? "").length <= 1

// text typed keeps today's rules; text inserted at once (paste, drop) that
// they reject is read as a formatted number
const readChange = (
  e: React.ChangeEvent<HTMLInputElement>,
  allowNegative: boolean,
) => {
  const raw = e.target.value.replace(",", ".")
  const event = e.nativeEvent as InputEvent
  if (
    isValid(raw, allowNegative) ||
    !event.inputType?.startsWith("insert") ||
    isKeystroke(event)
  ) {
    return raw
  }
  return normalizeDecimalText(e.target.value, allowNegative) ?? raw
}

export function DecimalInput({
  value,
  onValueChange,
  onStringChange,
  allowNegative = false,
  onFocus,
  onBlur,
  prefix,
  suffix,
  className,
  ...props
}: DecimalInputProps) {
  const isStringMode = Boolean(onStringChange)
  const [local, setLocal] = useState(() => fmt(value))
  const focused = useRef(false)

  useEffect(() => {
    if (!focused.current) setLocal(fmt(value))
  }, [value])

  const input = (
    <Input
      inputMode="decimal"
      {...props}
      className={cn(prefix && "pl-8", suffix && "pr-8", className)}
      type="text"
      value={
        focused.current ? local : isStringMode ? (value as string) : fmt(value)
      }
      onFocus={e => {
        focused.current = true
        setLocal(isStringMode ? (value as string) : fmt(value))
        onFocus?.(e)
      }}
      onChange={e => {
        const raw = readChange(e, allowNegative)
        if (!isValid(raw, allowNegative)) return
        setLocal(raw)
        if (onStringChange) {
          onStringChange(raw)
        } else if (onValueChange) {
          const n = parseFloat(raw)
          onValueChange(raw === "" ? null : isNaN(n) ? null : n)
        }
      }}
      onBlur={e => {
        focused.current = false
        if (!isStringMode) {
          const n = parseFloat(local)
          setLocal(isNaN(n) ? "" : String(n))
        }
        onBlur?.(e)
      }}
    />
  )

  if (!prefix && !suffix) return input

  return (
    <div className="relative">
      {prefix && (
        <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-muted-foreground pointer-events-none">
          {prefix}
        </span>
      )}
      {input}
      {suffix && (
        <span className="absolute right-3 top-1/2 -translate-y-1/2 text-sm text-muted-foreground pointer-events-none">
          {suffix}
        </span>
      )}
    </div>
  )
}
