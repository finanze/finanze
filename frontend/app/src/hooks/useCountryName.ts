import { useCallback, useMemo } from "react"
import { useI18n } from "@/i18n"

export function useCountryName(): (code: string) => string {
  const { locale } = useI18n()
  const names = useMemo(
    () => new Intl.DisplayNames([locale], { type: "region" }),
    [locale],
  )
  return useCallback((code: string) => names.of(code) ?? code, [names])
}
