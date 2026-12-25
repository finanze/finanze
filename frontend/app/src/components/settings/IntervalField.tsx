import { useId } from "react"
import { AlertTriangle } from "lucide-react"
import { StepSlider, type StepSliderOption } from "@/components/ui/StepSlider"

interface IntervalFieldProps<T extends string> {
  label: string
  description: string
  options: StepSliderOption<T>[]
  value: T
  onValueChange: (value: T) => void
  warning?: string
  "data-testid": string
}

export function IntervalField<T extends string>({
  label,
  description,
  options,
  value,
  onValueChange,
  warning,
  "data-testid": testId,
}: IntervalFieldProps<T>) {
  const id = useId()
  const showWarning =
    !!warning &&
    options.some(option => option.value === value && option.warning)

  return (
    <div data-testid={testId} className="space-y-3">
      <div className="space-y-1">
        <p id={id} className="text-sm font-medium">
          {label}
        </p>
        <p className="text-xs text-muted-foreground">{description}</p>
      </div>
      <StepSlider
        options={options}
        value={value}
        onValueChange={onValueChange}
        aria-labelledby={id}
        data-testid={`${testId}-option`}
      />
      <div aria-live="polite" className="empty:!mt-0">
        {showWarning && (
          <div
            data-testid={`${testId}-warning`}
            className="flex items-start gap-2 rounded-md bg-amber-500/10 p-2 text-xs text-amber-700 dark:text-amber-400"
          >
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 flex-shrink-0" />
            <p>{warning}</p>
          </div>
        )}
      </div>
    </div>
  )
}
