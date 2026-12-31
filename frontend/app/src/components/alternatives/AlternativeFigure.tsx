import type { ReactNode } from "react"

export function AlternativeFigure({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <div>
      <div className="text-xs text-muted-foreground font-medium mb-0.5">
        {label}
      </div>
      <div className="text-foreground">{children}</div>
    </div>
  )
}
