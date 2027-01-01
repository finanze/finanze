import { describe, expect, it } from "vitest"

import { DataSource } from "@/types"
import type { AlternativeEntry } from "@/types/historic"
import {
  AlternativeCategory,
  AlternativeState,
  AlternativeStructure,
  AlternativeValueSource,
  type AlternativeDetail,
} from "@/types/position"
import {
  categoryColors,
  closedStateOf,
  collectedOf,
  companyMultiple,
  findOngoingEntry,
  gainOf,
  indexOngoingEntries,
  multipleOf,
  toAlternativeHolding,
  valueByCategory,
} from "@/utils/alternatives"

const owner = { entity: "Hub", entityId: "hub", entityAccountId: null }

const detail = (
  overrides: Partial<AlternativeDetail> = {},
): AlternativeDetail => ({
  id: "stake-1",
  key: "key-1",
  name: "Solar Startup",
  structure: AlternativeStructure.EQUITY,
  category: AlternativeCategory.STARTUP,
  amount: 1000,
  pending_amount: 1000,
  market_value: 1000,
  value_source: AlternativeValueSource.COST,
  currency: "EUR",
  start: "2025-01-10",
  state: AlternativeState.ACTIVE,
  source: DataSource.MANUAL,
  ...overrides,
})

const record = (overrides: Partial<AlternativeEntry> = {}): AlternativeEntry =>
  ({
    id: "record-1",
    name: "Solar Startup",
    entity: { id: "hub", name: "Hub" },
    entity_account_id: null,
    structure: AlternativeStructure.EQUITY,
    category: AlternativeCategory.STARTUP,
    currency: "EUR",
    invested: 1000,
    effective_maturity: null,
    related_txs: [],
    source: DataSource.MANUAL,
    ...overrides,
  }) as unknown as AlternativeEntry

describe("the categories", () => {
  const { OTHER, STARTUP } = AlternativeCategory

  it("gives each name its own color, whatever its capitals", () => {
    const colorOf = categoryColors(["Farm land", STARTUP, "Art"], ["Boats"])
    const colors = ["Art", "Farm land", "Boats", STARTUP, OTHER].map(colorOf)

    expect(new Set(colors).size).toBe(5)
    expect(colorOf("farm LAND")).toBe(colorOf("Farm land"))
  })

  it("keeps the colors of what is held when more are known", () => {
    const held = ["Farm land", "Wine"]
    const before = categoryColors(held, [])
    const after = categoryColors(held, ["Art", "Wine"])

    expect(held.map(after)).toEqual(held.map(before))
  })

  it("shares the color of the other ones when none is left", () => {
    const names = ["a", "b", "c", "d", "e", "f"]
    const colorOf = categoryColors(names)

    expect(names.filter(name => colorOf(name) === colorOf(OTHER))).toEqual([
      "e",
      "f",
    ])
    expect(colorOf("constructor")).toBe(colorOf(OTHER))
  })

  it("adds up what is held of each one", () => {
    expect(
      valueByCategory([
        { category: "Farm land", value: 100 },
        { category: STARTUP, value: 250 },
        { category: "farm land", value: 200 },
        { category: OTHER, value: 0 },
      ]),
    ).toEqual([
      { category: "Farm land", value: 300 },
      { category: STARTUP, value: 250 },
    ])
  })
})

describe("what an alternative paid back", () => {
  it("is the capital recovered when nothing else is known", () => {
    expect(collectedOf(1000, 700)).toBe(300)
    expect(collectedOf(1000, 1200)).toBe(0)
  })

  it("adds the interests once fees and taxes are taken out", () => {
    expect(
      collectedOf(1000, 700, {
        returned: 350,
        interests: 50,
        net_return: 340,
      }),
    ).toBe(340)
  })

  it("counts a sale above the cost in full", () => {
    expect(
      collectedOf(1000, 0, { returned: 1500, interests: 0, net_return: 1490 }),
    ).toBe(1490)
  })

  it("keeps the capital told by the position when no movement tells it", () => {
    expect(
      collectedOf(1000, 600, { returned: 20, interests: 20, net_return: 18 }),
    ).toBe(418)
  })
})

describe("gain and multiples", () => {
  it("count what was already collected", () => {
    expect(gainOf({ value: 900, collected: 300, invested: 1000 })).toBe(200)
    expect(multipleOf(900, 300, 1000)).toBe(1.2)
  })

  it("have no multiple without an investment", () => {
    expect(multipleOf(900, 0, 0)).toBeNull()
  })

  it.each([
    [null, null],
    [{ entry_company_value: 2_000_000 }, null],
    [{ entry_company_value: 0, company_value: 3_000_000 }, null],
    [{ entry_company_value: 2_000_000, company_value: 2_000_000 }, null],
    [{ entry_company_value: 2_000_000, company_value: 3_000_000 }, 1.5],
  ])("compare the company only when both values help: %j", (info, expected) => {
    expect(companyMultiple(info)).toBe(expected)
  })
})

describe("the record of an investment still held", () => {
  it("is found by its own key when kept by hand", () => {
    const mine = record({ manual_key: "alternative:key-1" })
    const index = indexOngoingEntries([mine])

    expect(findOngoingEntry(index, detail(), owner)).toBe(mine)
    expect(
      findOngoingEntry(index, detail({ key: "key-2" }), owner),
    ).toBeUndefined()
    expect(findOngoingEntry(index, detail({ key: null }), owner)).toBe(
      undefined,
    )
  })

  it("is found by its name within its entity and account when synced", () => {
    const synced = record({ source: DataSource.REAL, name: "solar startup " })
    const index = indexOngoingEntries([synced])
    const held = detail({ source: DataSource.REAL })

    expect(findOngoingEntry(index, held, owner)).toBe(synced)
    expect(
      findOngoingEntry(index, held, { ...owner, entityId: "other" }),
    ).toBeUndefined()
    expect(
      findOngoingEntry(index, held, { ...owner, entityAccountId: "second" }),
    ).toBeUndefined()
  })

  it("leaves out the finished ones", () => {
    const index = indexOngoingEntries([
      record({
        manual_key: "alternative:key-1",
        effective_maturity: "2026-01-01",
      }),
    ])

    expect(index.size).toBe(0)
  })
})

describe("a held investment", () => {
  it("shows a stake at its value and its newest valuation first", () => {
    const valuation = (id: string, date: string) => ({
      id,
      date,
      value: 1500,
      entity_id: "hub",
      asset_key: "key-1",
      pending_amount: 1000,
    })
    const holding = toAlternativeHolding(
      detail({
        market_value: 1500,
        value_source: AlternativeValueSource.VALUATION,
        value_date: "2026-02-01",
        valuations: [
          valuation("old", "2025-06-01"),
          valuation("new", "2026-02-01"),
        ],
      }),
      owner,
    )

    expect(holding.value).toBe(1500)
    expect(holding.valued).toBe(true)
    expect(holding.valuations.map(v => v.id)).toEqual(["new", "old"])
    expect(holding.purchaseRecorded).toBe(false)
  })

  it("shows a loan at the capital still to be paid back", () => {
    const holding = toAlternativeHolding(
      detail({
        structure: AlternativeStructure.LENDING,
        pending_amount: 600,
        market_value: 5000,
        profitability: 0.1,
      }),
      owner,
      record({
        returned: 450,
        interests: 50,
        net_return: 440,
        related_txs: [
          { id: "buy", type: "INVESTMENT", date: "2025-01-10" },
          { id: "first", type: "REPAYMENT", date: "2025-06-10" },
          { id: "last", type: "INTEREST", date: "2025-12-10" },
        ],
      } as unknown as Partial<AlternativeEntry>),
    )

    expect(holding.value).toBe(600)
    expect(holding.valued).toBe(false)
    expect(holding.collected).toBe(440)
    expect(holding.expectedProfit).toBe(60)
    expect(holding.payments.map(payment => payment.id)).toEqual([
      "last",
      "first",
    ])
    expect(holding.purchaseRecorded).toBe(true)
  })
})

describe("what was put in", () => {
  const contributions = (...amounts: [string, string, number][]) =>
    toAlternativeHolding(
      detail({ amount: 1200, start: "2025-01-10" }),
      owner,
      record({
        invested: 1200,
        related_txs: amounts.map(([id, date, amount]) => ({
          id,
          type: "INVESTMENT",
          currency: "EUR",
          date,
          amount,
        })),
      } as unknown as Partial<AlternativeEntry>),
    ).contributions.map(({ date, amount }) => [date.slice(0, 10), amount])

  it("lists every purchase, the last first", () => {
    expect(
      contributions(["a", "2025-01-10", 1000], ["b", "2026-02-01", 200]),
    ).toEqual([
      ["2026-02-01", 200],
      ["2025-01-10", 1000],
    ])
  })

  it("counts what no purchase explains on the first day", () => {
    expect(contributions(["b", "2026-02-01", 200])).toEqual([
      ["2026-02-01", 200],
      ["2025-01-10", 1000],
    ])
    expect(contributions()).toEqual([["2025-01-10", 1200]])
  })
})

describe("how a finished investment ended", () => {
  it.each([
    [AlternativeStructure.EQUITY, "COMPLETED", "SOLD"],
    [AlternativeStructure.EQUITY, "DEFAULTED", "FAILED"],
    [AlternativeStructure.LENDING, "COMPLETED", "REPAID"],
    [AlternativeStructure.LENDING, "DEFAULTED", "DEFAULTED"],
    [AlternativeStructure.EQUITY, "LISTED", "LISTED"],
    [AlternativeStructure.EQUITY, null, null],
  ])("%s %s is %s", (structure, state, expected) => {
    expect(closedStateOf({ structure, state })).toBe(expected)
  })
})
