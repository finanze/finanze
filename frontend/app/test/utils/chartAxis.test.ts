import { describe, expect, it } from "vitest"

import { AXIS_GAP, axisWidth, formatShortAmount } from "@/utils/chartAxis"

describe("formatShortAmount", () => {
  it.each([
    [0, "0"],
    [750, "750"],
    [2500, "2,5K"],
    [150000, "150K"],
    [-20000, "-20K"],
    [1200000, "1,2M"],
  ])("writes %d in as little as possible", (value, expected) => {
    expect(formatShortAmount(value, "es-ES")).toBe(expected)
  })
})

describe("axisWidth", () => {
  it("fits the longest label and leaves only the gap when they are hidden", () => {
    expect(axisWidth(["0", "150K"])).toBe(axisWidth(["150K"]))
    expect(axisWidth(["-150K"])).toBeGreaterThan(axisWidth(["150K"]))
    expect(axisWidth(["", ""])).toBe(AXIS_GAP)
  })
})
