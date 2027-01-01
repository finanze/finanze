import { useId } from "react"

import { Label } from "@/components/ui/Label"
import { cn } from "@/lib/utils"

interface SelectFieldProps<T extends string> {
  label: string
  value: T
  options: readonly T[]
  labelOf: (option: T) => string
  onChange: (value: T) => void
  className?: string
}

export function SelectField<T extends string>({
  label,
  value,
  options,
  labelOf,
  onChange,
  className,
}: SelectFieldProps<T>) {
  const id = useId()
  return (
    <div className={cn("min-w-0 space-y-1.5", className)}>
      <Label htmlFor={id} className="block truncate text-xs font-normal">
        {label}
      </Label>
      <select
        id={id}
        value={value}
        onChange={event => onChange(event.target.value as T)}
        className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        {options.map(option => (
          <option key={option} value={option}>
            {labelOf(option)}
          </option>
        ))}
      </select>
    </div>
  )
}
