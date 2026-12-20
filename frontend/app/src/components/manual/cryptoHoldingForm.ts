import type { HoldingTransactionFields } from "./holdings/HoldingFormTransactions"
import { roundPrice } from "./holdings/holdingUtils"
import { parseNumberInput } from "@/utils/manualData"

/** What the form of a coin keeps of its amount and cost. */
export interface CryptoCostFields extends Omit<
  HoldingTransactionFields,
  "shares" | "market_value" | "currency"
> {
  amount: string
  investment_currency: string
  // what the saved price of the coin is in
  _price_currency: string
}

/** A number as text with every digit it has, never as "1e-8". */
export const plainNumber = (value: number | null | undefined): string =>
  value == null || !Number.isFinite(value)
    ? ""
    : value.toLocaleString("en-US", {
        useGrouping: false,
        maximumFractionDigits: 20,
      })

/** An average price as the form shows it: exact enough for any amount, without
 * the endless digits a division leaves. */
export const averageInput = (value: number | null | undefined): string =>
  value == null ? "" : plainNumber(Number(value.toPrecision(10)))

/** The invested amount and average price of a coin: the one typed last, and
 * the other worked out from it and the amount held. */
export function cryptoCost(
  form: Pick<
    CryptoCostFields,
    | "amount"
    | "initial_investment"
    | "average_buy_price"
    | "_last_investment_field"
  >,
): { initial: string; average: string } {
  const initial = form.initial_investment.trim()
  const average = form.average_buy_price.trim()
  const amount = parseNumberInput(form.amount)
  const held = amount != null && amount > 0 ? amount : null
  if (form._last_investment_field === "average") {
    const price = parseNumberInput(average)
    if (price != null) {
      return {
        initial: held != null ? plainNumber(roundPrice(price * held)) : "",
        average,
      }
    }
  }
  if (form._last_investment_field === "initial") {
    const paid = parseNumberInput(initial)
    if (paid != null) {
      return { initial, average: held != null ? averageInput(paid / held) : "" }
    }
  }
  return { initial, average }
}

/** The currency the trades of the coin are in: the one its cost is kept in,
 * or else the one of its price. */
export const cryptoTradeCurrency = (
  form: Pick<CryptoCostFields, "investment_currency" | "_price_currency">,
  defaultCurrency?: string | null,
): string =>
  (form.investment_currency || form._price_currency || defaultCurrency || "")
    .trim()
    .toUpperCase()

/** The form of a coin as the forms of stocks and funds are, which the section
 * for its transactions works with. */
export function asHoldingForm<Form extends CryptoCostFields>(
  form: Form,
  defaultCurrency?: string | null,
): Form & HoldingTransactionFields {
  return {
    ...form,
    shares: form.amount,
    // a coin is worth what it quotes, which is not typed
    market_value: "",
    currency: cryptoTradeCurrency(form, defaultCurrency),
  }
}
