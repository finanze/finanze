import { describe, expect, it } from "vitest"

import { axisTicks, groupBy, shadeOf } from "@/utils/rentalFinancings"

describe("shadeOf", () => {
  it("goes from the plainest to the best", () => {
    const values = [100, 150, 300]
    expect(values.map(value => shadeOf(value, values).strength)).toEqual([
      0, 0.25, 1,
    ])
    expect(values.map(value => shadeOf(value, values, true).strength)).toEqual([
      1, 0.75, 0,
    ])
  })

  it("measures from zero once there are losses", () => {
    const values = [-400, -100, 200]
    expect(values.map(value => shadeOf(value, values))).toEqual([
      { isNegative: true, strength: 1 },
      { isNegative: true, strength: 0.25 },
      { isNegative: false, strength: 0.5 },
    ])
  })

  it("does not favour any when they are all the same", () => {
    expect(shadeOf(5, [5, 5])).toEqual({ isNegative: false, strength: 0.5 })
  })
})

describe("axisTicks", () => {
  it("marks round values within the range", () => {
    expect(axisTicks(-429, 389)).toEqual([-400, -200, 0, 200])
    expect(axisTicks(0, 750)).toEqual([0, 200, 400, 600])
    expect(axisTicks(0, 1)).toHaveLength(6)
    const rates = axisTicks(-0.2, 0.126)
    expect(rates).toHaveLength(4)
    expect(rates[0]).toBeCloseTo(-0.2)
    expect(rates[2]).toBe(0)
  })

  it("can go around the range", () => {
    expect(axisTicks(-429, 389, true)).toEqual([-600, -400, -200, 0, 200, 400])
    expect(axisTicks(0, 1000, true)).toEqual([0, 200, 400, 600, 800, 1000])
  })

  it("has a single one without a range", () => {
    expect(axisTicks(3, 3)).toEqual([3])
  })
})

it("groups in the order they appear", () => {
  expect(groupBy([3, 1, 5, 2], value => value % 2)).toEqual([
    [1, [3, 1, 5]],
    [0, [2]],
  ])
})
