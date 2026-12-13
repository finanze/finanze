import { describe, expect, it } from "vitest"
import { normalizeDecimalText } from "@/utils/decimalText"

describe("normalizeDecimalText", () => {
  it.each([
    ["1.234,56", "1234.56"],
    ["1,234.56", "1234.56"],
    ["1.234.567,89", "1234567.89"],
    ["1,234,567.89", "1234567.89"],
    ["1.234.567", "1234567"],
    ["1,234,567", "1234567"],
    ["1,234,567.", "1234567."],
    [",5", ".5"],
    ["0,00000001", "0.00000001"],
  ])("takes the last of mixed separators as decimal: %s", (text, expected) => {
    expect(normalizeDecimalText(text)).toBe(expected)
  })

  it.each([
    ["1.234", "1.234"],
    ["1,234", "1.234"],
    ["12,5", "12.5"],
    ["1.", "1."],
    [".5", ".5"],
  ])("keeps a lone separator as decimal: %s", (text, expected) => {
    expect(normalizeDecimalText(text)).toBe(expected)
  })

  it.each([
    [" 12.5 ", "12.5"],
    ["\t12,5\n", "12.5"],
    ["12,50 €", "12.50"],
    ["€1,234.56", "1234.56"],
    ["€ 1.234,56", "1234.56"],
    ["$1,234.56", "1234.56"],
    ["US$ 1,234.56", "1234.56"],
    ["R$ 1.234,56", "1234.56"],
    ["£12.30", "12.30"],
    ["1.234,56 EUR", "1234.56"],
    ["EUR 1.234,56", "1234.56"],
    ["CHF 1'234.56", "1234.56"],
    ["1 234,56 zł", "1234.56"],
    ["kr 1 234,56", "1234.56"],
    ["1 234,56", "1234.56"],
    ["1\u00a0234,56", "1234.56"],
    ["1\u202f234,56", "1234.56"],
    ["1\u2009234,56\u00a0€", "1234.56"],
    ["1 234 567", "1234567"],
    ["1'234.56", "1234.56"],
    ["1\u2019234.56", "1234.56"],
    ["1'234'567", "1234567"],
    ["+1.234,56 €", "1234.56"],
    ["Fr 1'234.50", "1234.50"],
    ["1 234,50 Kč", "1234.50"],
    ["1.234,56 lei", "1234.56"],
    ["NZ$12.5", "12.5"],
  ])("strips spaces, currencies and apostrophes: %j", (text, expected) => {
    expect(normalizeDecimalText(text)).toBe(expected)
  })

  it.each([
    ["-1.234,56", "-1234.56"],
    ["-1,234.56 €", "-1234.56"],
    ["1.234,56-", "-1234.56"],
    ["-€1,234.56", "-1234.56"],
    ["€-1,234.56", "-1234.56"],
    ["1.234,56 €-", "-1234.56"],
    ["\u22121\u00a0234,56\u00a0€", "-1234.56"],
    ["- 12,5", "-12.5"],
  ])("keeps a minus where negatives are allowed: %j", (text, expected) => {
    expect(normalizeDecimalText(text, true)).toBe(expected)
  })

  it.each(["-1.234,56", "1.234,56-", "-€12", "\u221212,5"])(
    "rejects a minus where negatives are not allowed: %j",
    text => {
      expect(normalizeDecimalText(text)).toBeNull()
      expect(normalizeDecimalText(text, false)).toBeNull()
    },
  )

  it.each([
    "",
    "   ",
    "€",
    "-",
    ".",
    "abc",
    "12a34",
    "1e-7",
    "1.2.",
    "1..2",
    "1.2.3",
    "1,23,456.78",
    "12.34.567",
    "1.234,5,6",
    "1,234,56.7",
    "1.234'567,89",
    "12 5",
    "--12",
    "-12-",
    "+-12",
    "12,50 € (EUR)",
    "1/2",
    "EUROS 12",
    "abc",
    "7abc",
    "eur 12",
    "€€12",
    "12 EUR €",
  ])("rejects what cannot be read as a number: %j", text => {
    expect(normalizeDecimalText(text, true)).toBeNull()
  })
})
