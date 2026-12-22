import { Globe } from "lucide-react"
import * as Flags from "country-flag-icons/react/3x2"

type FlagCode = keyof typeof Flags

function isFlagCode(code: string): code is FlagCode {
  return Object.prototype.hasOwnProperty.call(Flags, code)
}

export default function CountryFlagIcon({ code }: { code: string }) {
  if (!isFlagCode(code)) return <Globe className="h-4 w-4" aria-hidden="true" />
  const Flag = Flags[code]
  return <Flag className="h-full w-full" aria-hidden="true" />
}
