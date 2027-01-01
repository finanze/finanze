import { render } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

vi.mock("@/services/api", () => ({}))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => ({}) }))
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))

import { manualPositionConfigs } from "@/components/manual/manualPositionConfigs"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import en from "@/i18n/locales/en.json"
import { DataSource } from "@/types"
import {
  AlternativeCategory,
  AlternativeInterestPayment,
  AlternativeState,
  AlternativeStructure,
  AlternativeValueSource,
  type AlternativeDetail,
} from "@/types/position"

const config = manualPositionConfigs.alternatives
const t = ((path: string) => path) as never

const newForm = (changes: Record<string, unknown> = {}) => ({
  ...config.createEmptyForm({ defaultCurrency: "EUR" }),
  entity_id: "hub",
  name: " Solar Startup ",
  amount: "1000",
  start: "2025-01-10",
  ...changes,
})

const newLoan = (changes: Record<string, unknown> = {}) =>
  newForm({ structure: AlternativeStructure.LENDING, ...changes })

const build = (
  form: ReturnType<typeof newForm>,
  previous?: ManualPositionDraft<AlternativeDetail>,
) =>
  config.buildEntryFromForm(form, {
    previous,
    defaultCurrency: "EUR",
  }) as AlternativeDetail

const payload = (
  entry: AlternativeDetail,
  draft: Partial<ManualPositionDraft<AlternativeDetail>> = {},
) => config.toPayloadEntry({ ...entry, ...draft } as never)

const saved = (
  overrides: Partial<AlternativeDetail> = {},
): ManualPositionDraft<AlternativeDetail> =>
  ({
    id: "stake-1",
    localId: "stake-1",
    originalId: "stake-1",
    entityId: "hub",
    entityName: "Hub",
    key: "key-1",
    name: "Solar Startup",
    structure: AlternativeStructure.EQUITY,
    category: AlternativeCategory.STARTUP,
    state: AlternativeState.ACTIVE,
    amount: 1000,
    pending_amount: 1000,
    market_value: 1500,
    value_source: AlternativeValueSource.VALUATION,
    value_date: "2026-01-01",
    currency: "EUR",
    start: "2025-01-10",
    info: { shares: 10, tax_relief: true },
    valuations: [
      {
        id: "valuation-1",
        entity_id: "hub",
        asset_key: "key-1",
        date: "2026-01-01",
        value: 1500,
        pending_amount: 1000,
      },
    ],
    source: DataSource.MANUAL,
    ...overrides,
  }) as ManualPositionDraft<AlternativeDetail>

const edit = (
  draft: ManualPositionDraft<AlternativeDetail>,
  changes: Record<string, unknown> = {},
) => build({ ...config.draftToForm(draft), ...changes } as never, draft)

describe("adding a stake", () => {
  it("is worth what was paid when no value is given", () => {
    const entry = build(newForm())

    expect(entry.name).toBe("Solar Startup")
    expect(entry.market_value).toBe(1000)
    expect(entry.value_source).toBe(AlternativeValueSource.COST)
    expect(payload(entry)).not.toHaveProperty("market_value")
  })

  it("sends the value given and the data of the company", () => {
    const entry = build(
      newForm({
        market_value: "2500",
        shares: "12",
        entry_company_value: "2000000",
        company_value: "5000000",
        tax_relief: "true",
      }),
    )

    expect(payload(entry)).toMatchObject({
      market_value: 2500,
      info: {
        shares: 12,
        entry_company_value: 2000000,
        company_value: 5000000,
        tax_relief: true,
      },
    })
  })
})

describe("adding a loan", () => {
  it("takes out the capital already paid back", () => {
    const entry = build(
      newLoan({
        interest_rate: "9.5",
        maturity: "2027-01-10",
        recovered: "250",
        interest_payment: AlternativeInterestPayment.QUARTERLY,
        variable_interest: "true",
        market_value: "9999",
      }),
    )

    expect(payload(entry)).toMatchObject({
      amount: 1000,
      pending_amount: 750,
      interest_rate: 0.095,
      maturity: "2027-01-10",
      info: {
        interest_payment: AlternativeInterestPayment.QUARTERLY,
        variable_interest: true,
      },
    })
    expect(payload(entry)).not.toHaveProperty("market_value")
  })

  it("needs neither an interest nor a maturity", () => {
    expect(config.validateForm(newLoan(), { t } as never)).toEqual({})
    expect(payload(build(newLoan()))).toMatchObject({
      interest_rate: null,
      maturity: null,
    })
  })
})

describe("editing an alternative", () => {
  it("keeps its key and sees no change when nothing was touched", () => {
    const draft = saved()
    const entry = edit(draft)

    expect(entry.key).toBe("key-1")
    expect(config.normalizeDraftForCompare({ ...draft, ...entry })).toEqual(
      config.normalizeDraftForCompare(draft),
    )
  })

  it("adds new capital to its value, which its valuations tell", () => {
    const contributed = { amount: "1200", contributed_on: "2026-02-01" }
    const entry = edit(saved(), {
      ...contributed,
      amount_change: "CONTRIBUTION",
    })

    expect(entry.market_value).toBe(1700)
    const sent = payload(entry, { originalId: "stake-1" })
    expect(sent).not.toHaveProperty("market_value")
    expect(sent).toMatchObject({
      pending_amount: 1200,
      tx_options: {
        amount_change: { kind: "CONTRIBUTION", date: "2026-02-01" },
      },
    })
  })

  it("keeps its value when the amount was wrong", () => {
    const larger = edit(saved(), {
      amount: "1200",
      amount_change: "CORRECTION",
    })
    expect(larger).toMatchObject({ pending_amount: 1200, market_value: 1500 })
    expect(payload(larger)).toMatchObject({
      tx_options: { amount_change: { kind: "CORRECTION" } },
    })

    const smaller = edit(saved(), { amount: "800" })
    expect(smaller).toMatchObject({ pending_amount: 800, market_value: 1500 })
    expect(payload(smaller)).not.toHaveProperty("tx_options")

    const atCost = { market_value: 1000, value_source: "COST" as never }
    expect(edit(saved(atCost), { amount: "800" }).market_value).toBe(800)
  })

  it("compares with what is saved when it is edited twice before saving", () => {
    const draft = saved()
    const change = {
      amount_change: "CONTRIBUTION",
      contributed_on: "2026-02-01",
    }
    const first = { ...draft, ...edit(draft, { amount: "1200", ...change }) }

    expect(config.draftToForm(first as never)).toMatchObject({
      saved_amount: "1000",
      ...change,
    })
    const second = edit(first as never, { amount: "1300" })
    expect(second).toMatchObject({ pending_amount: 1300, market_value: 1800 })
    const back = edit({ ...first, ...second } as never, { amount: "1000" })
    expect(back.market_value).toBe(1500)
    expect(payload(back)).not.toHaveProperty("tx_options")
  })

  it("asks what a larger amount is", () => {
    const fields = (changes: Record<string, unknown>) => {
      const { container } = render(
        <>
          {config.renderFormFields({
            form: { ...config.draftToForm(saved()), ...changes },
            errors: {},
            t,
            currencyOptions: ["EUR"],
            entityOptions: [],
            locale: "en",
          } as never)}
        </>,
      )
      return container.querySelector("[data-testid=alternative-amount-change]")
    }

    expect(fields({})).toBeNull()
    expect(fields({ amount: "900" })).toBeNull()
    expect(fields({ amount: "1200", currency: "USD" })).toBeNull()
    const question = fields({ amount: "1200" })
    expect(question?.textContent).toContain("amountChange.contribution")
    expect(question?.textContent).not.toContain("amountChange.date")
    expect(
      fields({ amount: "1200", amount_change: "CONTRIBUTION" })?.textContent,
    ).toContain("amountChange.date")
  })

  it("keeps what a partly sold stake already recovered", () => {
    const entry = edit(
      saved({
        pending_amount: 400,
        market_value: 900,
        state: AlternativeState.PARTIALLY_SOLD,
      }),
      { name: "Renamed" },
    )

    expect(entry.pending_amount).toBe(400)
    expect(entry.market_value).toBe(900)
    expect(entry.state).toBe(AlternativeState.PARTIALLY_SOLD)
  })
})

describe("the category", () => {
  const { OTHER, STARTUP } = AlternativeCategory

  it.each([
    ["the name given to another one", OTHER, " Farm land ", "Farm land"],
    ["the other ones when it has no name", OTHER, "  ", OTHER],
    ["the one chosen, whatever was typed before", STARTUP, "Farm", STARTUP],
  ])("is %s", (_, category, category_name, expected) => {
    const entry = build(newForm({ category, category_name }))

    expect(payload(entry)).toMatchObject({ category: expected })
  })

  it("comes back to the form and can be changed", () => {
    const draft = saved({ category: "Farm land" })

    expect(config.draftToForm(draft)).toMatchObject({
      category: OTHER,
      category_name: "Farm land",
    })
    expect(edit(draft).category).toBe("Farm land")
    expect(edit(draft, { category_name: "" }).category).toBe(OTHER)
    expect(edit(draft, { category: STARTUP }).category).toBe(STARTUP)
  })

  it("only asks for a name when it is another one", () => {
    const fields = (category: string) =>
      render(
        <>
          {config.renderFormFields({
            form: newForm({ category }),
            errors: {},
            t,
            currencyOptions: ["EUR"],
            entityOptions: [],
            locale: "en",
          } as never)}
        </>,
      ).container.querySelector("#category_name")

    expect(fields(STARTUP)).toBeNull()
    expect(fields(OTHER)).not.toBeNull()
  })
})

describe("what the form does not accept", () => {
  const errorsOf = (form: ReturnType<typeof newForm>) =>
    Object.keys(config.validateForm(form, { t } as never))

  it.each([
    ["no name", newForm({ name: " " }), ["name"]],
    ["no start", newForm({ start: "" }), ["start"]],
    ["no amount", newForm({ amount: "" }), ["amount"]],
    ["an amount of zero", newForm({ amount: "0" }), ["amount"]],
    [
      "a value that is no number",
      newForm({ market_value: "x" }),
      ["market_value"],
    ],
    [
      "more paid back than lent",
      newLoan({ recovered: "1000.01" }),
      ["recovered"],
    ],
    [
      "a maturity before the start",
      newLoan({ maturity: "2025-01-09" }),
      ["maturity"],
    ],
  ])("%s", (_, form, expected) => {
    expect(errorsOf(form)).toEqual(expected)
  })

  it.each([
    ["without saying what it is", {}, ["amount_change"]],
    ["put in with no day", { contributed_on: "" }, ["contributed_on"]],
    [
      "put in before the start",
      { contributed_on: "2025-01-09" },
      ["contributed_on"],
    ],
    [
      "put in on a day to come",
      { contributed_on: "2999-01-01" },
      ["contributed_on"],
    ],
    ["put in on the first day", { contributed_on: "2025-01-10" }, []],
    ["that was wrong", { amount_change: "CORRECTION" }, []],
  ])("a larger amount %s", (_, changes, expected) => {
    const amount_change = "contributed_on" in changes ? "CONTRIBUTION" : ""
    const form = {
      ...config.draftToForm(saved()),
      amount: "1200",
      amount_change,
      ...changes,
    }

    expect(errorsOf(form as never)).toEqual(expected)
  })

  it("forgets what belongs to the other form", () => {
    expect(
      errorsOf(newForm({ recovered: "5000", maturity: "2020-01-01" })),
    ).toEqual([])
    expect(errorsOf(newLoan({ shares: "x" }))).toEqual([])
  })
})
