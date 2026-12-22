import { lazy, Suspense } from "react"
import { Globe } from "lucide-react"

function FlagUnavailable() {
  return <Globe className="h-4 w-4" aria-hidden="true" />
}

const CountryFlagIcon = lazy(() =>
  import("./CountryFlagIcon").catch(() => ({ default: FlagUnavailable })),
)

interface CountryFlagProps {
  code: string
  className?: string
}

export function CountryFlag({ code, className }: CountryFlagProps) {
  return (
    <span
      className={`inline-flex items-center justify-center overflow-hidden rounded-sm ${className ?? ""}`}
    >
      <Suspense fallback={null}>
        <CountryFlagIcon code={code} />
      </Suspense>
    </span>
  )
}
