import * as React from "react"
import * as SliderPrimitive from "@radix-ui/react-slider"
import { cn } from "@/lib/utils"
import { prepareHaptic, triggerHaptic } from "@/lib/capacitor/haptics"
import { useSlideGesture } from "@/hooks/useSlideGesture"

export interface StepSliderOption<T extends string> {
  value: T
  label: string
  warning?: boolean
}

interface StepSliderProps<T extends string> {
  options: StepSliderOption<T>[]
  value: T
  onValueChange: (value: T) => void
  disabled?: boolean
  id?: string
  className?: string
  "aria-label"?: string
  "aria-labelledby"?: string
  "data-testid"?: string
}

const THUMB_SIZE = 16
// A release right after the last step would feel like a second step
const RELEASE_HAPTIC_GAP_MS = 150

// Radix keeps the thumb inside the track, so its centre moves from half a thumb
// in at the first step to half a thumb in at the last one; stops and labels follow it
const stopPosition = (index: number, count: number) => {
  const percent = count > 1 ? (index / (count - 1)) * 100 : 0
  const offset = THUMB_SIZE * (0.5 - percent / 100)
  return `calc(${percent}% + ${offset}px)`
}

function StepSlider<T extends string>({
  options,
  value,
  onValueChange,
  disabled,
  id,
  className,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
  "data-testid": testId,
}: StepSliderProps<T>) {
  const count = options.length
  const selectedIndex = Math.max(
    0,
    options.findIndex(option => option.value === value),
  )
  const [dragIndex, setDragIndex] = React.useState<number | null>(null)
  const shownIndex = dragIndex ?? selectedIndex
  const dragging = dragIndex !== null

  const warningIndexes = options
    .map((option, index) => (option.warning ? index : -1))
    .filter(index => index >= 0)
  const zoneStart = warningIndexes.length ? Math.min(...warningIndexes) : null
  const zoneEnd = warningIndexes.length ? Math.max(...warningIndexes) : null

  const commit = (index: number) => {
    setDragIndex(null)
    const option = options[index]
    if (option && option.value !== value) onValueChange(option.value)
  }

  const slideProps = useSlideGesture({
    disabled,
    onGrab: () => {
      triggerHaptic("grab")
      prepareHaptic("selection")
    },
    onSlide: index => {
      triggerHaptic("selection")
      setDragIndex(index)
    },
    onCommit: commit,
    onRelease: () => {
      setDragIndex(null)
      triggerHaptic("grab", RELEASE_HAPTIC_GAP_MS)
    },
  })

  return (
    <div className={cn("px-3", className)} data-testid={testId}>
      <SliderPrimitive.Root
        {...slideProps}
        value={[shownIndex]}
        min={0}
        max={Math.max(count - 1, 0)}
        step={1}
        disabled={disabled}
        className={cn(
          "relative flex h-6 w-full touch-pan-y select-none items-center data-[disabled]:cursor-not-allowed data-[disabled]:opacity-50",
          "[&>span:nth-child(2)]:transition-[left] [&>span:nth-child(2)]:ease-out motion-reduce:[&>span:nth-child(2)]:transition-none",
          dragging
            ? "[&>span:nth-child(2)]:duration-100"
            : "[&>span:nth-child(2)]:duration-200",
        )}
      >
        <SliderPrimitive.Track className="relative h-1 w-full grow rounded-full bg-muted">
          {zoneStart !== null && zoneEnd !== null && (
            <span
              aria-hidden
              className="absolute inset-y-0 rounded-full bg-amber-500/45 dark:bg-amber-500/55"
              style={{
                left: zoneStart === 0 ? 0 : stopPosition(zoneStart, count),
                width: `calc(${stopPosition(zoneEnd, count)} - ${
                  zoneStart === 0 ? "0px" : stopPosition(zoneStart, count)
                } + 3px)`,
              }}
            />
          )}
          {options.map((option, index) => (
            <span
              key={option.value}
              aria-hidden
              className={cn(
                "absolute top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full transition-[background-color,transform] duration-200",
                index === shownIndex && "scale-0",
                option.warning
                  ? "bg-amber-600 dark:bg-amber-400"
                  : "bg-muted-foreground/45",
              )}
              style={{ left: stopPosition(index, count) }}
            />
          ))}
        </SliderPrimitive.Track>
        <SliderPrimitive.Thumb
          id={id}
          aria-label={ariaLabel}
          aria-labelledby={ariaLabelledBy}
          aria-valuetext={options[shownIndex]?.label}
          className={cn(
            "relative block h-4 w-4 cursor-grab rounded-full border-2 bg-background shadow-md transition-[transform,border-color,box-shadow] duration-200 after:absolute after:-inset-3 after:content-[''] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background active:scale-125 active:cursor-grabbing active:shadow-lg data-[disabled]:cursor-not-allowed",
            options[shownIndex]?.warning
              ? "border-amber-500 dark:border-amber-400"
              : "border-primary",
          )}
        />
      </SliderPrimitive.Root>
      <div aria-hidden className="relative h-6">
        {options.map((option, index) => (
          <button
            key={option.value}
            type="button"
            tabIndex={-1}
            disabled={disabled}
            data-testid={testId ? `${testId}-${option.value}` : undefined}
            onClick={() => {
              if (index !== selectedIndex) triggerHaptic("selection")
              commit(index)
            }}
            className={cn(
              "absolute top-0 -translate-x-1/2 whitespace-nowrap rounded px-1 py-0.5 text-xs tabular-nums transition-[color,transform] duration-200 disabled:cursor-not-allowed",
              index === shownIndex
                ? "scale-110 font-semibold text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
            style={{ left: stopPosition(index, count) }}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  )
}

export { StepSlider }
