import { describe, expect, it } from "vitest"
import {
  computeAdjustedKpis,
  computeForecastKpis,
  getAssetDistribution,
  getRealEstateOwnedEquityTotal,
} from "@/utils/financialDataUtils"
import type {
  ExchangeRates,
  RealEstate,
  RealEstateEquityForecast,
} from "@/types"
import { ProductType, type EntitiesPosition } from "@/types/position"

const RATES: ExchangeRates = { EUR: { USD: 1.25 } }
const OPTIONS = {
  includePending: false,
  includeCardExpenses: false,
  includeRealEstate: true,
  includeResidences: true,
  includeLoans: true,
}

const property = (
  id: string,
  { equity, value = 200000, debt = 130000, ...rest }: any = {},
): RealEstate =>
  ({
    id,
    currency: "EUR",
    basic_info: { name: id, is_residence: false, is_rented: true },
    purchase_info: { date: "2020-01-01", price: 0, expenses: [] },
    valuation_info: { estimated_market_value: value, valuations: [] },
    flows: [
      { flow_subtype: "LOAN", payload: { principal_outstanding: debt } },
      { flow_subtype: "RENT", payload: {} },
    ],
    analysis: equity === undefined ? null : { equity },
    ...rest,
  }) as unknown as RealEstate

const forecast = (
  id: string,
  equity: number,
  currency = "EUR",
): RealEstateEquityForecast => ({ id, equity_at_target: equity, currency })

const withLoan = (outstanding: number): EntitiesPosition =>
  ({
    positions: {
      bank: [
        {
          entity: { id: "bank", name: "Bank" },
          products: {
            [ProductType.LOAN]: {
              entries: [
                {
                  hash: "car",
                  principal_outstanding: outstanding,
                  currency: "EUR",
                },
              ],
            },
          },
        },
      ],
    },
  }) as unknown as EntitiesPosition

const project = (
  forecasts: RealEstateEquityForecast[],
  options = OPTIONS,
  properties: RealEstate[] = [],
) =>
  computeForecastKpis(
    withLoan(10000),
    withLoan(4000),
    "EUR",
    RATES,
    [],
    properties,
    forecasts,
    options,
  ).projectedTotalAssets

describe("property equity", () => {
  it("is the one calculated by the backend", () => {
    expect(
      getRealEstateOwnedEquityTotal(
        [
          property("a", { equity: 96000 }),
          property("b", { equity: 50000, currency: "USD" }),
        ],
        "EUR",
        RATES,
      ),
    ).toBe(136000)
  })

  it("is worked out when the backend could not", () => {
    expect(getRealEstateOwnedEquityTotal([property("a")], "EUR", RATES)).toBe(
      70000,
    )
    expect(getRealEstateOwnedEquityTotal(undefined, "EUR", RATES)).toBe(0)
  })

  it("takes from the wealth what is owed over the value", () => {
    const properties = [
      property("a", { equity: 70000 }),
      property("b", { equity: -20000 }),
    ]

    expect(
      computeAdjustedKpis(null, "EUR", RATES, [], properties, OPTIONS)
        .adjustedTotalAssets,
    ).toBe(50000)
    expect(
      getAssetDistribution({ positions: {} }, "EUR", RATES, [], properties),
    ).toEqual([expect.objectContaining({ type: "REAL_ESTATE", value: 50000 })])
  })
})

describe("projected wealth", () => {
  it("converts each property from its currency", () => {
    expect(project([forecast("a", 80000), forecast("b", 50000, "USD")])).toBe(
      80000 + 40000 - 4000,
    )
  })

  it("leaves residences out when they are hidden", () => {
    const home = property("home", {
      basic_info: { name: "Home", is_residence: true, is_rented: false },
    })

    expect(
      project(
        [forecast("a", 80000), forecast("home", 50000)],
        { ...OPTIONS, includeResidences: false },
        [home],
      ),
    ).toBe(76000)
  })

  it("subtracts what will be left of the other loans", () => {
    expect(project([])).toBe(-4000)
  })
})
