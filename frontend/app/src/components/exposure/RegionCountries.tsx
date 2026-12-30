import { useState } from "react"

import { useCountryName } from "@/hooks/useCountryName"
import { useI18n } from "@/i18n"
import type { ExposureCode, REGIONS } from "@/types/instrumentExposure"

// Mirrors the regions of the backend, with their largest markets first. The
// ones with the name of their country tell it already
const REGION_COUNTRIES: Partial<
  Record<ExposureCode & (typeof REGIONS)[number], string>
> = {
  EUROZONE:
    "FR DE NL ES IT IE AD AT BE BG CY EE FI GR HR LT LU LV MC ME MT PT SI SK SM XK",
  REST_OF_EUROPE: "CH SE DK NO IS LI FO GI GL",
  EMERGING_EUROPE:
    "PL TR CZ HU RO RU AL AM AZ BA BY GE KG KZ MD MK RS TJ TM UA UZ",
  LATIN_AMERICA:
    "BR MX CL CO PE AR AG AI AW BB BM BO BS BZ CR CU CW DM DO EC FK GD GF GP GT GY HN HT JM KN KY LC MQ MS NI PA PR PY SR SV SX TC TT UY VC VE VG VI",
  MIDDLE_EAST: "IL SA AE QA KW BH IQ IR JO LB OM PS SY YE",
  AFRICA:
    "ZA EG MA NG KE TN AO BF BI BJ BW CD CF CG CI CM CV DJ DZ ER ET GA GH GM GN GQ GW KM LR LS LY MG ML MR MU MW MZ NA NE RE RW SC SD SL SN SO SS ST SZ TD TG TZ UG ZM ZW",
  AUSTRALASIA: "AU NZ FJ NC PF PG",
  DEVELOPED_ASIA: "KR TW HK SG MO BN",
  EMERGING_ASIA: "CN IN ID TH MY PH BD BT KH LA LK MM MN MV NP PK TL VN",
}
const SHOWN = 6

/** What a region is made of, as its name does not always tell it. */
export function RegionCountries({ code }: { code: ExposureCode }) {
  const { t, locale } = useI18n()
  const countryName = useCountryName("short")
  const [expandedCode, setExpandedCode] = useState<ExposureCode | null>(null)

  const countries = REGION_COUNTRIES[code as keyof typeof REGION_COUNTRIES]
  if (!countries) return null

  const names = countries.split(" ").map(countryName)
  const rest = names.slice(SHOWN).sort((a, b) => a.localeCompare(b, locale))
  const isExpanded = expandedCode === code

  return (
    <p className="text-xs text-muted-foreground" data-testid="region-countries">
      {[...names.slice(0, SHOWN), ...(isExpanded ? rest : [])].join(", ")}
      {rest.length > 0 && !isExpanded && (
        <>
          {" "}
          <button
            type="button"
            onClick={() => setExpandedCode(code)}
            className="whitespace-nowrap font-medium text-foreground underline-offset-2 hover:underline"
          >
            {t.management.categoryLegend.showMore.replace(
              "{count}",
              String(rest.length),
            )}
          </button>
        </>
      )}
    </p>
  )
}
