import { cn } from "@/lib/utils"

const RADIUS = 7
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

interface GoalRingProps {
  ratio: number
  reached: boolean
  className?: string
}

export function GoalRing({ ratio, reached, className }: GoalRingProps) {
  const filled = Math.min(Math.max(ratio, 0), 1)

  return (
    <svg
      viewBox="0 0 18 18"
      className={cn("h-[18px] w-[18px] shrink-0 -rotate-90", className)}
      aria-hidden
      data-testid="goal-ring"
    >
      <circle
        cx="9"
        cy="9"
        r={RADIUS}
        fill="none"
        strokeWidth="2.5"
        className="stroke-current opacity-20"
      />
      {filled > 0 && (
        <circle
          cx="9"
          cy="9"
          r={RADIUS}
          fill="none"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={CIRCUMFERENCE * (1 - filled)}
          className={cn(
            "transition-[stroke-dashoffset] duration-500 motion-reduce:transition-none",
            reached ? "stroke-emerald-500" : "stroke-current opacity-80",
          )}
        />
      )}
    </svg>
  )
}
