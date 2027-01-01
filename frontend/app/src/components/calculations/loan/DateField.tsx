import { useId } from "react"

import { DatePicker } from "@/components/ui/DatePicker"
import { Label } from "@/components/ui/Label"
import { cn } from "@/lib/utils"

interface DateFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  /** Latest selectable day. */
  maxDate?: string
  fromYear?: number
  error?: string
  className?: string
}

export function DateField({
  label,
  value,
  onChange,
  error,
  className,
  ...picker
}: DateFieldProps) {
  const id = useId()
  return (
    <div className={cn("min-w-0 space-y-1.5", className)}>
      <Label htmlFor={id} className="block truncate text-xs font-normal">
        {label}
      </Label>
      <DatePicker
        id={id}
        value={value}
        onChange={onChange}
        isCompact
        className={cn("px-3", error && "border-red-500")}
        {...picker}
      />
      {error && <p className="text-xs text-red-500">{error}</p>}
    </div>
  )
}
