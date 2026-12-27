import { afterEach, describe, expect, it, vi } from "vitest"
import {
  formatCompactNumber,
  formatCurrency,
  formatDate,
  formatNumber,
  formatPercentage,
  formatSignedNumber,
  lowercaseLabel,
} from "@/lib/formatters"

describe("digit grouping", () => {
  it.each([
    ["es-ES", "1.234,5"],
    ["it-IT", "1.234,5"],
    ["pt-PT", "1\u00a0234,5"],
    ["en-US", "1,234.5"],
  ])("groups four-digit numbers in %s", (locale, grouped) => {
    expect(formatNumber(1234.5, locale)).toBe(grouped)
    expect(formatSignedNumber(1234.5, locale)).toBe(`+${grouped}`)
  })

  it("preserves default and custom precision for grouped quantities", () => {
    expect(formatNumber(1234.56789, "es-ES")).toBe("1.234,5679")
    expect(
      formatNumber(1234.56789, "es-ES", { maximumFractionDigits: 3 }),
    ).toBe("1.234,568")
    expect(
      formatNumber(1234.56789, "es-ES", { maximumFractionDigits: 6 }),
    ).toBe("1.234,56789")
  })

  it("formats compact chart labels without a currency symbol", () => {
    expect(formatCompactNumber(12500, "en-US")).toBe("12.5K")
  })

  it("groups currency and percentages while preserving decimal precision", () => {
    expect(formatCurrency(1234.5, "es-ES", "EUR")).toContain("1.234,50")
    expect(formatCurrency(1234.5, "es-ES", "USDT")).toBe("1.234,50 USDT")
    expect(formatPercentage(1234.5, "es-ES")).toContain("1.234,5")
  })
})

describe("formatDate", () => {
  const date = "2024-02-05T12:00:00"

  afterEach(() => vi.unstubAllEnvs())

  it.each(["America/New_York", "Europe/Madrid", "Asia/Tokyo"])(
    "keeps a day without time in %s",
    timeZone => {
      vi.stubEnv("TZ", timeZone)

      expect(formatDate("2024-02-05", "en-US")).toBe("Feb 5, 2024")
      expect(formatDate("2024-02-01", "pt-PT")).toBe("1 fev. 2024")
    },
  )

  it("uses an abbreviated Portuguese month in the Spanish compact layout", () => {
    expect(formatDate(date, "pt-PT")).toBe("5 fev. 2024")
    expect(formatDate(date, "es-ES")).toBe("5 feb 2024")
  })

  it.each([
    [{ day: "numeric", month: "short" }, "5 fev."],
    [{ month: "short", year: "2-digit" }, "fev. 24"],
    [{ month: "short", year: "numeric" }, "fev. 2024"],
    [{ weekday: "short", day: "numeric", month: "short" }, "segunda, 5 fev."],
  ] satisfies [Intl.DateTimeFormatOptions, string][])(
    "keeps abbreviated month names with %j",
    (options, expected) => {
      expect(formatDate(new Date(date), "pt-PT", options)).toBe(expected)
    },
  )

  it("uses the requested time zone for both the date and month name", () => {
    expect(
      formatDate("2024-02-01T00:30:00Z", "pt-PT", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "America/New_York",
      }),
    ).toBe("31 jan. 2024")
  })

  it.each(["en-US", "es-ES", "it-IT", "de-DE", "fr-FR"])(
    "preserves native compact formatting in %s",
    locale => {
      expect(formatDate(date, locale)).toBe(
        new Intl.DateTimeFormat(locale, {
          day: "numeric",
          month: "short",
          year: "numeric",
        }).format(new Date(date)),
      )
    },
  )

  it.each([
    [{ dateStyle: "long" }, "5 de fevereiro de 2024"],
    [{ day: "2-digit", month: "2-digit", year: "numeric" }, "05/02/2024"],
  ] satisfies [Intl.DateTimeFormatOptions, string][])(
    "preserves explicit long or numeric Portuguese dates with %j",
    (options, expected) => {
      expect(formatDate(date, "pt-PT", options)).toBe(expected)
    },
  )
})

describe("lowercaseLabel", () => {
  it.each(["en-US", "es-ES", "it-IT", undefined])(
    "lowercases labels in %s",
    locale => {
      expect(lowercaseLabel("Funds", locale)).toBe("funds")
    },
  )

  it("keeps noun capitalization in German", () => {
    expect(lowercaseLabel("Fonds", "de-DE")).toBe("Fonds")
  })
})
