import { X } from "lucide-react"
import { CountrySelect } from "@/components/CountrySelect"
import { Badge } from "@/components/ui/Badge"
import { Button } from "@/components/ui/Button"
import { Label } from "@/components/ui/Label"
import { useDetectedCountry } from "@/hooks/useDetectedCountry"
import { useI18n } from "@/i18n"

const LABEL_ID = "tax-residence-label"

interface TaxResidenceFieldProps {
  value: string | null
  onChange: (code: string | null) => void
}

export function TaxResidenceField({ value, onChange }: TaxResidenceFieldProps) {
  const { t } = useI18n()
  const detected = useDetectedCountry()
  const copy = t.settings.taxResidence

  return (
    <div data-testid="tax-residence" className="space-y-2">
      <Label id={LABEL_ID}>{copy.label}</Label>
      <p className="text-xs text-muted-foreground">
        {copy.description}
        {__CONNECTIONS__ && ` ${copy.bankHint}`}
      </p>
      <div className="flex items-center gap-2">
        <CountrySelect
          value={value ?? detected?.code ?? null}
          onChange={onChange}
          labelId={LABEL_ID}
          className="min-w-0 flex-1 sm:max-w-xs"
          badge={
            !value &&
            detected && (
              <Badge variant="secondary" className="shrink-0 font-medium">
                {detected.isFallback ? copy.byDefault : copy.detected}
              </Badge>
            )
          }
        />
        {value ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={copy.clear}
            onClick={() => onChange(null)}
          >
            <X className="h-4 w-4" />
          </Button>
        ) : (
          detected && (
            <Button
              type="button"
              variant="outline"
              onClick={() => onChange(detected.code)}
            >
              {t.common.confirm}
            </Button>
          )
        )}
      </div>
    </div>
  )
}
