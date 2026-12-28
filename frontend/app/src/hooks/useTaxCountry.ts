import { useAppContext } from "@/context/AppContext"
import { useDetectedCountry } from "@/hooks/useDetectedCountry"

/** Where the user pays taxes, or seems to until it is set. */
export function useTaxCountry(): string | null {
  const { settings } = useAppContext()
  const detected = useDetectedCountry()
  return settings.general.taxResidenceCountry ?? detected?.code ?? null
}
