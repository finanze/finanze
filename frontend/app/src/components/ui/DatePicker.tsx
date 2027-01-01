import * as React from "react"
import {
  CalendarIcon,
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ChevronUpIcon,
  XIcon,
} from "lucide-react"
import { DayPicker } from "react-day-picker"
import { addMonths, format, parse, startOfMonth } from "date-fns"
import {
  animate,
  motion,
  useMotionValue,
  useReducedMotion,
  type Transition,
} from "framer-motion"
import { de, enUS, es, fr, it, pt } from "date-fns/locale"
import { cn } from "@/lib/utils"
import { triggerHaptic } from "@/lib/capacitor/haptics"
import { Button } from "./Button"
import { Popover, PopoverContent, PopoverTrigger } from "./Popover"
import { useI18n, type Locale } from "@/i18n"

interface DatePickerProps {
  value?: string
  onChange?: (value: string) => void
  placeholder?: string
  disabled?: boolean
  className?: string
  contentClassName?: string
  id?: string
  /** Latest selectable day, as yyyy-MM-dd. */
  maxDate?: string
  /** First year offered by the year picker. */
  fromYear?: number
  /** Opens the calendar as soon as it is shown. */
  defaultOpen?: boolean
  /** For narrow places: the date with a short month and nothing to clear it. */
  isCompact?: boolean
}

const localeMap = {
  "en-US": enUS,
  "es-ES": es,
  "it-IT": it,
  "de-DE": de,
  "pt-PT": pt,
  "fr-FR": fr,
} satisfies Record<Locale, typeof enUS>

type SwipeState = {
  x: number
  y: number
  time: number
  axis: "x" | "y" | null
}

const SWIPE_LOCK_DISTANCE = 8
const SWIPE_MIN_DISTANCE = 50
const SWIPE_COMMIT_RATIO = 0.25
const SWIPE_MIN_VELOCITY = 0.3
const SWIPE_TRANSITION: Transition = { duration: 0.2, ease: [0, 0, 0.58, 0.8] }

function DatePicker({
  value = "",
  onChange,
  placeholder,
  disabled = false,
  className,
  contentClassName,
  id,
  maxDate,
  fromYear,
  defaultOpen = false,
  isCompact = false,
}: DatePickerProps) {
  const { locale, t } = useI18n()
  const [isOpen, setIsOpen] = React.useState(defaultOpen)
  const lastDate = maxDate
    ? parse(maxDate, "yyyy-MM-dd", new Date())
    : undefined
  const lastMonth = lastDate
    ? new Date(lastDate.getFullYear(), lastDate.getMonth(), 1)
    : undefined
  const [currentMonth, setCurrentMonth] = React.useState<Date>(() => {
    if (value) {
      return parse(value, "yyyy-MM-dd", new Date())
    }
    const now = new Date()
    return lastMonth && now > lastMonth ? lastMonth : now
  })
  // a far date is reached by its year, then its month, then its day
  const [step, setStep] = React.useState<"days" | "years" | "months">("days")
  const [pickedYear, setPickedYear] = React.useState(() =>
    new Date().getFullYear(),
  )
  const selectedYearRef = React.useRef<HTMLButtonElement>(null)
  const selectedMonthRef = React.useRef<HTMLButtonElement>(null)
  const captionRef = React.useRef<HTMLButtonElement>(null)
  // where focus goes once a step is shown, after a pick moved to it
  const focusStep = React.useRef(false)
  const dragX = useMotionValue(0)
  const gridRef = React.useRef<HTMLTableElement>(null)
  const swipe = React.useRef<SwipeState | null>(null)
  const isSliding = React.useRef(false)
  const reducedMotion = useReducedMotion()
  const swipeTransition: Transition = reducedMotion
    ? { duration: 0 }
    : SWIPE_TRANSITION
  const SwipeMonthGrid = React.useMemo(() => {
    /* eslint-disable react/prop-types */
    function SwipeGrid({
      role,
      className,
      style,
      children,
      "aria-label": ariaLabel,
      "aria-multiselectable": ariaMultiselectable,
    }: React.TableHTMLAttributes<HTMLTableElement>) {
      return (
        <motion.table
          ref={gridRef}
          role={role}
          aria-label={ariaLabel}
          aria-multiselectable={ariaMultiselectable}
          className={cn(className, "touch-pan-y")}
          style={{ ...style, x: dragX }}
        >
          {children}
        </motion.table>
      )
    }
    /* eslint-enable react/prop-types */
    return SwipeGrid
  }, [dragX])
  const dateLocale = localeMap[locale]
  const selectedDate = value
    ? parse(value, "yyyy-MM-dd", new Date())
    : undefined

  const handleDateSelect = (date: Date | undefined) => {
    if (date) {
      triggerHaptic("selection")
      const formattedDate = format(date, "yyyy-MM-dd")
      onChange?.(formattedDate)
      setIsOpen(false)
    }
  }

  const handleClear = (e: React.MouseEvent) => {
    e.stopPropagation()
    onChange?.("")
  }

  const showStep = (next: "days" | "years" | "months") => {
    focusStep.current = true
    setStep(next)
  }

  const handleYearSelect = (year: number) => {
    setPickedYear(year)
    showStep("months")
  }

  const handleMonthSelect = (month: number) => {
    const newDate = new Date(pickedYear, month, 1)
    setCurrentMonth(lastMonth && newDate > lastMonth ? lastMonth : newDate)
    showStep("days")
  }

  const handleOpenChange = (open: boolean) => {
    // it always opens on the days
    if (open) setStep("days")
    setIsOpen(open)
  }

  React.useEffect(() => {
    if (step === "years")
      selectedYearRef.current?.scrollIntoView?.({ block: "center" })
    if (!focusStep.current) return
    focusStep.current = false
    const target =
      step === "years"
        ? selectedYearRef.current
        : step === "months"
          ? selectedMonthRef.current
          : captionRef.current
    target?.focus()
  }, [step])

  const slideMonth = async (step: number, width: number) => {
    if (
      lastMonth &&
      step > 0 &&
      startOfMonth(addMonths(currentMonth, step)) > lastMonth
    ) {
      await animate(dragX, 0, swipeTransition)
      isSliding.current = false
      return
    }
    await animate(dragX, -step * width, swipeTransition)
    setCurrentMonth(month => addMonths(month, step))
    dragX.set(step * width)
    await animate(dragX, 0, swipeTransition)
    isSliding.current = false
  }

  const handleSwipeStart = (e: React.TouchEvent) => {
    if (isSliding.current || !gridRef.current?.contains(e.target as Node))
      return
    const touch = e.touches[0]
    swipe.current = {
      x: touch.clientX,
      y: touch.clientY,
      time: Date.now(),
      axis: null,
    }
  }

  const handleSwipeMove = (e: React.TouchEvent) => {
    const start = swipe.current
    if (!start) return
    const touch = e.touches[0]
    const dx = touch.clientX - start.x
    const dy = touch.clientY - start.y
    if (!start.axis) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE_LOCK_DISTANCE) return
      start.axis = Math.abs(dx) > Math.abs(dy) ? "x" : "y"
    }
    if (start.axis === "x") dragX.set(dx)
  }

  const handleSwipeEnd = (e: React.TouchEvent) => {
    const start = swipe.current
    swipe.current = null
    if (start?.axis !== "x") return
    const dx = e.changedTouches[0].clientX - start.x
    const distance = Math.abs(dx)
    const width = gridRef.current?.offsetWidth ?? 0
    const velocity = distance / Math.max(Date.now() - start.time, 1)
    const commit =
      distance > width * SWIPE_COMMIT_RATIO ||
      (distance > SWIPE_MIN_DISTANCE && velocity > SWIPE_MIN_VELOCITY)
    if (commit) {
      isSliding.current = true
      slideMonth(dx < 0 ? 1 : -1, width)
    } else {
      animate(dragX, 0, swipeTransition)
    }
  }

  const handleSwipeCancel = () => {
    if (swipe.current?.axis === "x") animate(dragX, 0, swipeTransition)
    swipe.current = null
  }

  const generateYearRange = () => {
    const currentYear = currentMonth.getFullYear()
    const startYear = fromYear ?? currentYear - 10
    const endYear = lastDate ? lastDate.getFullYear() : currentYear + 30
    const years: number[] = []
    for (let year = startYear; year <= endYear; year++) years.push(year)
    return years
  }

  const displayValue = selectedDate
    ? format(selectedDate, isCompact ? "PP" : "PPP", { locale: dateLocale })
    : ""

  return (
    <div className="relative">
      <Popover open={isOpen} onOpenChange={handleOpenChange}>
        <PopoverTrigger asChild>
          <Button
            id={id}
            variant="outline"
            disabled={disabled}
            className={cn(
              "w-full justify-start text-left font-normal",
              !value && "text-muted-foreground",
              className,
            )}
          >
            <CalendarIcon className="mr-2 h-4 w-4 flex-shrink-0" />
            <span
              className={cn("flex-1 truncate", value && !isCompact && "pr-6")}
            >
              {displayValue || (placeholder ?? t.transactions.form.pickDate)}
            </span>
          </Button>
        </PopoverTrigger>

        {value && !disabled && !isCompact && (
          <button
            type="button"
            aria-label={t.common.clear}
            className="absolute right-0 top-1/2 z-10 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            onClick={handleClear}
          >
            <XIcon className="h-4 w-4" />
          </button>
        )}

        <PopoverContent
          className={cn(
            "z-[18000] w-auto overflow-hidden p-4",
            contentClassName,
          )}
          data-no-expand
          onTouchStart={handleSwipeStart}
          onTouchMove={handleSwipeMove}
          onTouchEnd={handleSwipeEnd}
          onTouchCancel={handleSwipeCancel}
        >
          {step === "years" ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-medium">
                  {t.datePicker.selectYear}
                </h3>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setStep("days")}
                  className="h-6 w-6 p-0"
                >
                  <XIcon className="h-4 w-4" />
                </Button>
              </div>
              <div className="grid grid-cols-3 gap-2 max-h-48 overflow-y-auto">
                {generateYearRange().map(year => {
                  const isCurrent = year === currentMonth.getFullYear()
                  return (
                    <Button
                      key={year}
                      ref={isCurrent ? selectedYearRef : undefined}
                      aria-pressed={isCurrent}
                      variant={isCurrent ? "default" : "ghost"}
                      size="sm"
                      onClick={() => handleYearSelect(year)}
                      className="h-8 text-sm"
                    >
                      {year}
                    </Button>
                  )
                })}
              </div>
            </div>
          ) : step === "months" ? (
            <div className="space-y-2" data-testid="date-picker-months">
              <div className="flex items-center justify-between">
                <button
                  type="button"
                  className="rounded px-1 text-sm font-medium hover:bg-muted"
                  onClick={() => showStep("years")}
                >
                  {t.datePicker.selectMonth} · {pickedYear}
                </button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => showStep("days")}
                  className="h-6 w-6 p-0"
                  aria-label={t.common.close}
                >
                  <XIcon className="h-4 w-4" />
                </Button>
              </div>
              <div className="grid grid-cols-3 gap-2">
                {Array.from({ length: 12 }, (_, month) => {
                  const first = new Date(pickedYear, month, 1)
                  const isCurrent =
                    pickedYear === currentMonth.getFullYear() &&
                    month === currentMonth.getMonth()
                  const isDisabled = Boolean(lastMonth && first > lastMonth)
                  return (
                    <Button
                      key={month}
                      ref={
                        isCurrent || (month === 0 && !isDisabled)
                          ? selectedMonthRef
                          : undefined
                      }
                      aria-label={format(first, "LLLL yyyy", {
                        locale: dateLocale,
                      })}
                      aria-pressed={isCurrent}
                      variant={isCurrent ? "default" : "ghost"}
                      size="sm"
                      disabled={isDisabled}
                      onClick={() => handleMonthSelect(month)}
                      className="h-9 text-sm capitalize"
                    >
                      {format(first, "LLL", { locale: dateLocale })}
                    </Button>
                  )
                })}
              </div>
            </div>
          ) : (
            <DayPicker
              mode="single"
              selected={selectedDate}
              onSelect={handleDateSelect}
              month={currentMonth}
              onMonthChange={setCurrentMonth}
              endMonth={lastMonth}
              disabled={lastDate ? { after: lastDate } : undefined}
              locale={dateLocale}
              weekStartsOn={1}
              showOutsideDays={true}
              fixedWeeks={true}
              classNames={{
                nav: "absolute end-4 flex justify-between w-16 p-0.5",
                month_grid: "mt-4",
                caption_label:
                  "text-lg font-medium cursor-pointer hover:bg-muted rounded px-2 py-1",
                weekdays: "text-sm text-muted-foreground",
                weekday: "font-light",
                day_button: "cell h-9 w-9",
                selected:
                  "rounded-md bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground focus:bg-primary focus:text-primary-foreground",
                today:
                  "[&>button]:font-bold [&>button]:underline [&>button]:underline-offset-2",
                outside: "text-muted-foreground opacity-50",
                disabled: "text-muted-foreground opacity-50",
              }}
              components={{
                MonthGrid: SwipeMonthGrid,
                // eslint-disable-next-line react/prop-types
                CaptionLabel: ({ children, ...props }) => (
                  <span {...props}>
                    <button
                      ref={captionRef}
                      type="button"
                      onClick={() => showStep("years")}
                      className="cursor-pointer rounded px-2 py-1 transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {children}
                    </button>
                  </span>
                ),
                // eslint-disable-next-line react/prop-types
                Chevron: ({ orientation, ...props }) => {
                  switch (orientation) {
                    case "left":
                      return (
                        <ChevronLeftIcon {...props} className="h-full w-full" />
                      )
                    case "right":
                      return (
                        <ChevronRightIcon
                          {...props}
                          className="h-full w-full"
                        />
                      )
                    case "up":
                      return (
                        <ChevronUpIcon {...props} className="h-full w-full" />
                      )
                    case "down":
                      return (
                        <ChevronDownIcon {...props} className="h-full w-full" />
                      )
                    default:
                      return (
                        <ChevronRightIcon
                          {...props}
                          className="h-full w-full"
                        />
                      )
                  }
                },
              }}
            />
          )}
        </PopoverContent>
      </Popover>
    </div>
  )
}

export { DatePicker }
