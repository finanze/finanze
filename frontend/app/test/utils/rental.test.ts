import { describe, expect, it } from "vitest"

import { FlowFrequency, RealEstateFlowSubtype } from "@/types"
import type { RealEstateFlow } from "@/types"
import { InstallmentFrequency, InterestType } from "@/types/position"
import type { RentalAnalysis } from "@/types/rental"
import {
  buildRentalRequest,
  flowToInstallmentFrequency,
  installmentToFlowFrequency,
  pickRentalReturns,
} from "@/utils/rental"

const flow = (
  subtype: RealEstateFlowSubtype,
  payment: Record<string, unknown> = {},
  payload: Record<string, unknown> = {},
) =>
  ({
    flow_subtype: subtype,
    description: "",
    payload,
    periodic_flow: {
      amount: 100,
      frequency: FlowFrequency.MONTHLY,
      currency: "EUR",
      enabled: true,
      ...payment,
    },
  }) as unknown as RealEstateFlow

describe("installment frequencies", () => {
  it.each(Object.values(InstallmentFrequency))(
    "converts %s to a flow frequency and back",
    frequency => {
      expect(
        flowToInstallmentFrequency(installmentToFlowFrequency(frequency)),
      ).toBe(frequency)
    },
  )

  it("falls back to monthly without a known frequency", () => {
    expect(installmentToFlowFrequency(null)).toBe(FlowFrequency.MONTHLY)
  })

  it("has no installment frequency for the ones no loan uses", () => {
    expect(
      flowToInstallmentFrequency(FlowFrequency.EVERY_FOUR_MONTHS),
    ).toBeUndefined()
  })
})

describe("pickRentalReturns", () => {
  const full = { income: 1000 }
  const reduced = { income: 950 }

  it("counts the vacancy only when asked to", () => {
    const analysis = {
      full_occupancy: full,
      with_vacancy: reduced,
    } as RentalAnalysis
    expect(pickRentalReturns(analysis, false)).toBe(full)
    expect(pickRentalReturns(analysis, true)).toBe(reduced)
  })

  it("uses full occupancy when the property has no vacancy rate", () => {
    const analysis = {
      full_occupancy: full,
      with_vacancy: null,
    } as RentalAnalysis
    expect(pickRentalReturns(analysis, true)).toBe(full)
  })

  it("gives nothing without an analysis", () => {
    expect(pickRentalReturns(null, true)).toBeNull()
  })
})

describe("buildRentalRequest", () => {
  it("sorts the flows of the form by what they are", () => {
    const request = buildRentalRequest(
      {
        currency: "EUR",
        purchase_info: {
          price: 180000,
          expenses: [{ concept: "ITP", amount: 18000 }],
        },
        flows: [
          flow(RealEstateFlowSubtype.RENT, { amount: 900 }),
          flow(
            RealEstateFlowSubtype.COST,
            { amount: 300, frequency: FlowFrequency.YEARLY },
            { tax_deductible: true },
          ),
          flow(RealEstateFlowSubtype.SUPPLY, { enabled: false, until: "" }),
          flow(
            RealEstateFlowSubtype.LOAN,
            { amount: 600, currency: "USD", until: "2050-01-01" },
            {
              loan_amount: 140000,
              principal_outstanding: 130000,
              monthly_interests: 350,
              interest_type: InterestType.MIXED,
              interest_rate: 0.006,
              euribor_rate: 0.025,
              fixed_years: 5,
              fixed_interest_rate: 0.019,
            },
          ),
        ],
        rental_data: {
          marginal_tax_rate: 0.3,
          vacancy_rate: 0.05,
          amortizations: [{ amount: 4200 }],
        },
      },
      200000,
    )

    expect(request).toEqual({
      currency: "EUR",
      purchase_price: 180000,
      purchase_expenses: [18000],
      market_value: 200000,
      rents: [
        {
          amount: 900,
          frequency: "MONTHLY",
          currency: "EUR",
          enabled: true,
          until: null,
        },
      ],
      costs: [
        {
          amount: 300,
          frequency: "YEARLY",
          currency: "EUR",
          enabled: true,
          until: null,
          tax_deductible: true,
        },
        {
          amount: 100,
          frequency: "MONTHLY",
          currency: "EUR",
          enabled: false,
          until: null,
          tax_deductible: false,
        },
      ],
      loans: [
        {
          amount: 600,
          frequency: "MONTHLY",
          currency: "USD",
          enabled: true,
          until: "2050-01-01",
          loan_amount: 140000,
          principal_outstanding: 130000,
          installment_interests: 350,
          interest_type: "MIXED",
          interest_rate: 0.006,
          euribor_rate: 0.025,
          fixed_years: 5,
          fixed_interest_rate: 0.019,
        },
      ],
      vacancy_rate: 0.05,
      annual_amortizations: [4200],
      marginal_tax_rate: 0.3,
    })
  })

  it("stays valid while the form is still empty", () => {
    expect(
      buildRentalRequest(
        {
          currency: "EUR",
          purchase_info: { price: null, expenses: [] },
          flows: [],
        },
        undefined,
      ),
    ).toEqual({
      currency: "EUR",
      purchase_price: 0,
      purchase_expenses: [],
      market_value: 0,
      rents: [],
      costs: [],
      loans: [],
      vacancy_rate: null,
      annual_amortizations: [],
      marginal_tax_rate: null,
    })
  })
})
