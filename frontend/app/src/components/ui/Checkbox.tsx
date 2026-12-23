import * as React from "react"
import { Check, Minus } from "lucide-react"

import { cn } from "@/lib/utils"

interface CheckboxProps extends Omit<
  React.ComponentPropsWithoutRef<"input">,
  "type" | "checked" | "onChange"
> {
  // "indeterminate" when only some of what it stands for is
  checked: boolean | "indeterminate"
  onCheckedChange: (checked: boolean) => void
}

/** A small box, with an area around it to touch it comfortably that takes no
 * room. */
export function Checkbox({
  checked,
  onCheckedChange,
  disabled,
  className,
  ...props
}: CheckboxProps) {
  const inputRef = React.useRef<HTMLInputElement | null>(null)
  const partial = checked === "indeterminate"
  const Mark = partial ? Minus : Check

  React.useLayoutEffect(() => {
    if (inputRef.current) inputRef.current.indeterminate = partial
  })

  return (
    <label
      className={cn(
        "-m-3 inline-flex shrink-0 p-3",
        disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer",
        className,
      )}
    >
      <span className="relative inline-flex">
        <input
          {...props}
          ref={inputRef}
          type="checkbox"
          checked={checked === true}
          disabled={disabled}
          onChange={event => onCheckedChange(event.target.checked)}
          className={cn(
            "h-4 w-4 cursor-[inherit] appearance-none rounded border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
            checked
              ? "border-primary bg-primary"
              : "border-muted-foreground/60 bg-background",
          )}
        />
        {checked && (
          <Mark
            className="pointer-events-none absolute inset-0 m-auto h-3 w-3 text-primary-foreground"
            strokeWidth={3}
          />
        )}
      </span>
    </label>
  )
}
