import { describe, expect, it } from "vitest"

import { usualInterestWithholding } from "@/utils/interestWithholding"

describe("usualInterestWithholding", () => {
  it.each([
    ["ES", 19],
    ["PT", 28],
    ["IT", 26],
    ["FR", 31.4],
    ["DE", 26.375],
  ])("%s", (country, rate) => {
    expect(usualInterestWithholding(country)).toBe(rate)
  })

  it.each([null, "BE", "constructor"])("nothing is assumed for %s", country => {
    expect(usualInterestWithholding(country)).toBeNull()
  })
})
