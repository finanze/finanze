import { describe, expect, it } from "vitest"

import de from "@/i18n/locales/de.json"
import en from "@/i18n/locales/en.json"
import es from "@/i18n/locales/es.json"
import fr from "@/i18n/locales/fr.json"
import it_ from "@/i18n/locales/it.json"
import pt from "@/i18n/locales/pt.json"
import { formatIncompleteFetchMessage } from "@/utils/incompleteFetch"

describe("formatIncompleteFetchMessage", () => {
  it("names the affected networks and the last complete fetch", () => {
    expect(
      formatIncompleteFetchMessage(en, "en-US", {
        entity: "BTB Finance",
        affected: ["Base", "Polygon"],
        last_complete: "2026-12-20T10:00:00+00:00",
      }),
    ).toBe(
      "BTB Finance could not read everything (Base, Polygon), so your previous data was kept. Last complete fetch: Dec 20, 2026.",
    )
  })

  it.each([en, es, de, fr, it_, pt])(
    "leaves no placeholder when nothing is known",
    t => {
      const message = formatIncompleteFetchMessage(t as typeof en, "en-US", {
        entity: "BTB Finance",
        affected: [],
        last_complete: null,
      })
      expect(message).toContain(t.errors.INCOMPLETE_DATA_ALL)
      expect(message).toContain(t.errors.INCOMPLETE_DATA_NEVER)
      expect(message).not.toMatch(/[{}]/)
    },
  )
})
