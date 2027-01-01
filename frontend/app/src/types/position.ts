import { DataSource, EntityOrigin, HDWallet } from "."

export interface ManualEntryData {
  tracker_key?: string | null
  track?: boolean
}

export enum ProductType {
  ACCOUNT = "ACCOUNT",
  CARD = "CARD",
  LOAN = "LOAN",
  STOCK_ETF = "STOCK_ETF",
  FUND = "FUND",
  FUND_PORTFOLIO = "FUND_PORTFOLIO",
  DEPOSIT = "DEPOSIT",
  FACTORING = "FACTORING",
  REAL_ESTATE_CF = "REAL_ESTATE_CF",
  ALTERNATIVE = "ALTERNATIVE",
  REAL_ESTATE = "REAL_ESTATE",
  CROWDLENDING = "CROWDLENDING",
  CRYPTO = "CRYPTO",
  COMMODITY = "COMMODITY",
  BOND = "BOND",
  CREDIT = "CREDIT",
  DERIVATIVE = "DERIVATIVE",
  MARKET_FORECAST = "MARKET_FORECAST",
}

export enum AccountType {
  CHECKING = "CHECKING",
  VIRTUAL_WALLET = "VIRTUAL_WALLET",
  BROKERAGE = "BROKERAGE",
  SAVINGS = "SAVINGS",
  FUND_PORTFOLIO = "FUND_PORTFOLIO",
}

export enum CardType {
  CREDIT = "CREDIT",
  DEBIT = "DEBIT",
}

export enum LoanType {
  MORTGAGE = "MORTGAGE",
  STANDARD = "STANDARD",
}

export enum InterestType {
  FIXED = "FIXED",
  VARIABLE = "VARIABLE",
  MIXED = "MIXED",
}

export enum InstallmentFrequency {
  WEEKLY = "WEEKLY",
  BIWEEKLY = "BIWEEKLY",
  SEMIMONTHLY = "SEMIMONTHLY",
  MONTHLY = "MONTHLY",
  BIMONTHLY = "BIMONTHLY",
  QUARTERLY = "QUARTERLY",
  SEMIANNUAL = "SEMIANNUAL",
  YEARLY = "YEARLY",
}

export interface Account {
  id: string
  total: number
  currency: string
  type: AccountType
  name?: string | null
  iban?: string | null
  interest?: number | null
  retained?: number | null
  pending_transfers?: number | null
  source: DataSource
}

export interface Card {
  id: string
  currency: string
  type: CardType
  used: number
  active: boolean
  limit?: number | null
  name?: string | null
  ending?: string | null
  related_account?: string | null
  source: DataSource
}

export interface Loan {
  id: string
  type: LoanType
  currency: string
  current_installment: number
  interest_rate: number
  loan_amount: number
  next_payment_date?: string | null
  principal_outstanding: number
  principal_paid: number | null
  interest_type: InterestType
  installment_frequency?: InstallmentFrequency
  installment_interests?: number | null
  fixed_interest_rate?: number | null
  euribor_rate?: number | null
  fixed_years?: number | null
  name?: string | null
  creation: string
  maturity: string
  unpaid?: number | null
  hash?: string
  manual_data?: ManualEntryData | null
  source: DataSource
}

export enum EquityType {
  STOCK = "STOCK",
  ETF = "ETF",
}

export interface StockDetail {
  id: string
  name: string
  ticker: string
  isin: string
  market: string
  shares: number
  initial_investment: number
  average_buy_price: number
  market_value: number
  currency: string
  type: EquityType
  subtype?: string | null
  info_sheet_url?: string | null
  manual_data?: ManualEntryData | null
  issuer?: string | null
  source: DataSource
}

export interface FundPortfolio {
  id: string
  name?: string | null
  currency?: string | null
  initial_investment?: number | null
  market_value?: number | null
  account?: Account | null
  account_id?: string | null
  source: DataSource
}

export enum AssetType {
  EQUITY = "EQUITY",
  FIXED_INCOME = "FIXED_INCOME",
  MONEY_MARKET = "MONEY_MARKET",
  MIXED = "MIXED",
  OTHER = "OTHER",
}

export enum FundType {
  MUTUAL_FUND = "MUTUAL_FUND",
  PRIVATE_EQUITY = "PRIVATE_EQUITY",
  PENSION_FUND = "PENSION_FUND",
}

export interface FundDetail {
  id: string
  name: string
  isin: string
  market: string
  shares: number
  initial_investment: number
  average_buy_price: number
  market_value: number
  type: FundType
  asset_type?: AssetType | null
  currency: string
  portfolio?: FundPortfolio | null
  info_sheet_url?: string | null
  manual_data?: ManualEntryData | null
  issuer?: string | null
  source: DataSource
}

export interface FactoringDetail {
  id: string
  name: string
  amount: number
  currency: string
  interest_rate: number
  late_interest_rate: number
  profitability: number
  gross_interest_rate: number
  gross_late_interest_rate?: number | null
  start: string
  last_invest_date: string
  maturity: string
  type: string
  state: string
  source: DataSource
}

export interface RealEstateCFDetail {
  id: string
  name: string
  amount: number
  pending_amount: number
  currency: string
  interest_rate: number
  profitability: number
  start: string
  last_invest_date: string
  maturity: string
  type: string
  business_type: string
  state: string
  extended_maturity?: string | null
  extended_interest_rate?: number | null
  source: DataSource
}

export enum AlternativeStructure {
  EQUITY = "EQUITY",
  LENDING = "LENDING",
}

export enum AlternativeCategory {
  STARTUP = "STARTUP",
  AUDIOVISUAL = "AUDIOVISUAL",
  ENERGY = "ENERGY",
  COLLECTIBLE = "COLLECTIBLE",
  OTHER = "OTHER",
}

export enum AlternativeState {
  FUNDING = "FUNDING",
  ACTIVE = "ACTIVE",
  PARTIALLY_SOLD = "PARTIALLY_SOLD",
  LISTED = "LISTED",
  DISPUTE = "DISPUTE",
  SOLD = "SOLD",
  REPAID = "REPAID",
  FAILED = "FAILED",
}

export enum AlternativeInterestPayment {
  AT_MATURITY = "AT_MATURITY",
  MONTHLY = "MONTHLY",
  QUARTERLY = "QUARTERLY",
  SEMIANNUALLY = "SEMIANNUALLY",
  YEARLY = "YEARLY",
}

export enum AlternativeValueSource {
  COST = "COST",
  VALUATION = "VALUATION",
}

export interface AlternativeInfo {
  shares?: number | null
  // worth of the whole company, not of the stake
  entry_company_value?: number | null
  company_value?: number | null
  tax_relief?: boolean
  variable_interest?: boolean
  interest_payment?: AlternativeInterestPayment | null
}

export interface AlternativeValuation {
  id: string
  entity_id: string
  entity_account_id?: string | null
  asset_key: string
  date: string
  value: number
  pending_amount: number
  note?: string | null
}

export interface AlternativeDetail {
  id: string
  name: string
  structure: AlternativeStructure
  // an AlternativeCategory or any other name
  category: string
  amount: number
  // capital not recovered yet
  pending_amount: number
  market_value: number
  value_source: AlternativeValueSource
  value_date?: string | null
  currency: string
  start: string
  last_invest_date?: string | null
  state: AlternativeState
  interest_rate?: number | null
  maturity?: string | null
  profitability?: number | null
  info?: AlternativeInfo | null
  // the same in every update, unlike the id
  key?: string | null
  valuations?: AlternativeValuation[]
  source: DataSource
}

export interface SaveAlternativeValuationRequest {
  entity_id: string
  entity_account_id?: string | null
  key: string
  date: string
  value: number
  note?: string | null
}

export interface Accounts {
  entries: Account[]
}

export interface Cards {
  entries: Card[]
}

export interface Loans {
  entries: Loan[]
}

export interface StockInvestments {
  entries: StockDetail[]
}

export interface FundInvestments {
  entries: FundDetail[]
}

export interface FundPortfolios {
  entries: FundPortfolio[]
}

export interface FactoringInvestments {
  entries: FactoringDetail[]
}

export interface RealEstateCFInvestments {
  entries: RealEstateCFDetail[]
}

export interface AlternativeInvestments {
  entries: AlternativeDetail[]
}

export interface Deposit {
  id: string
  name: string
  amount: number
  currency: string
  expected_interests: number
  interest_rate: number
  creation: string
  maturity: string
  source: DataSource
}

export interface Deposits {
  entries: Deposit[]
}

export interface Crowdlending {
  id: string
  total: number
  weighted_interest_rate: number
  currency: string
  distribution: any
  entries: any[]
}

export enum CryptoCurrencyType {
  NATIVE = "NATIVE",
  TOKEN = "TOKEN",
}

export enum CryptoPositionType {
  HOLDING = "HOLDING",
  SUPPLIED = "SUPPLIED",
  BORROWED = "BORROWED",
  STAKED = "STAKED",
  LP = "LP",
  REWARD = "REWARD",
}

export interface CryptoAsset {
  id: string
  name: string
  symbol: string
  icon_urls?: string[] | null
  external_ids?: Record<string, string> | null
  contract_address?: string | null
}

export interface CryptoCurrencyPosition {
  id: string
  name: string
  symbol: string
  amount: number
  type: CryptoCurrencyType
  crypto_asset?: CryptoAsset | null
  contract_address?: string | null
  chain?: string
  protocol?: string
  position_type?: CryptoPositionType
  icon_url?: string
  market_value?: number | null
  currency?: string | null
  initial_investment?: number | null
  average_buy_price?: number | null
  investment_currency?: string | null
  source: DataSource
}

export interface CryptoCurrencyWallet {
  id?: string | null
  addresses?: string[] | null
  name?: string | null
  assets?: CryptoCurrencyPosition[] | null
  hd_wallet: HDWallet | null
}

export interface CryptoCurrencies {
  entries: CryptoCurrencyWallet[]
}

export enum CommodityType {
  GOLD = "GOLD",
  SILVER = "SILVER",
  PLATINUM = "PLATINUM",
  PALLADIUM = "PALLADIUM",
}

export enum WeightUnit {
  GRAM = "GRAM",
  TROY_OUNCE = "TROY_OUNCE",
}

export const COMMODITY_SYMBOLS = {
  [CommodityType.GOLD]: "XAU",
  [CommodityType.SILVER]: "XAG",
  [CommodityType.PLATINUM]: "XPT",
  [CommodityType.PALLADIUM]: "XPD",
}

export const WEIGHT_CONVERSIONS: Record<
  WeightUnit,
  Record<WeightUnit, number>
> = {
  [WeightUnit.GRAM]: {
    [WeightUnit.TROY_OUNCE]: 0.032150746568628,
    [WeightUnit.GRAM]: 1,
  },
  [WeightUnit.TROY_OUNCE]: {
    [WeightUnit.GRAM]: 31.1034768,
    [WeightUnit.TROY_OUNCE]: 1,
  },
}

export interface Commodity {
  id: string
  name: string
  amount: number
  unit: WeightUnit
  type: CommodityType
  initial_investment?: number | null
  average_buy_price?: number | null
  market_value?: number | null
  currency?: string | null
  // the day it was bought (YYYY-MM-DD), so its gains count from then
  purchase_date?: string | null
  // which saved piece this is, so its history follows it across edits
  piece_key?: string | null
}

export interface Commodities {
  entries: Commodity[]
}

export enum DerivativeContractType {
  PERPETUAL = "PERPETUAL",
  FUTURES = "FUTURES",
  KNOCK_OUT = "KNOCK_OUT",
  FACTOR = "FACTOR",
  WARRANT = "WARRANT",
  OPTIONS = "OPTIONS",
  CFD = "CFD",
  OTHER = "OTHER",
}

export enum PositionDirection {
  LONG = "LONG",
  SHORT = "SHORT",
}

export enum MarginType {
  CROSS = "CROSS",
  ISOLATED = "ISOLATED",
}

export interface DerivativeDetail {
  id: string
  symbol: string
  underlying_asset: ProductType
  contract_type: DerivativeContractType
  direction: PositionDirection
  size: number
  entry_price: number
  currency: string
  mark_price?: number | null
  market_value?: number | null
  unrealized_pnl?: number | null
  leverage?: number | null
  margin?: number | null
  margin_type?: MarginType | null
  liquidation_price?: number | null
  isin?: string | null
  strike_price?: number | null
  knock_out_price?: number | null
  ratio?: number | null
  issuer?: string | null
  underlying_symbol?: string | null
  underlying_isin?: string | null
  expiry?: string | null
  name?: string | null
  initial_investment?: number | null
  source: DataSource
}

export interface DerivativePositions {
  entries: DerivativeDetail[]
}

export interface MarketForecastDetail {
  id: string
  size: number
  entry_price: number
  currency: string
  mark_price?: number | null
  market_value?: number | null
  unrealized_pnl?: number | null
  expiry?: string | null
  name?: string | null
  initial_investment?: number | null
  market_key?: string | null
  event_key?: string | null
  outcome_key?: string | null
  market_url?: string | null
  icon_url?: string | null
  outcome?: string | null
  source: DataSource
}

export interface MarketForecastPositions {
  entries: MarketForecastDetail[]
}

export interface CreditDetail {
  id: string
  currency: string
  credit_limit: number
  drawn_amount: number
  interest_rate: number
  name?: string | null
  pledged_amount?: number | null
  creation?: string | null
  source: DataSource
}

export interface Credits {
  entries: CreditDetail[]
}

export type ProductPosition =
  | Accounts
  | Cards
  | Loans
  | StockInvestments
  | FundInvestments
  | FundPortfolios
  | FactoringInvestments
  | RealEstateCFInvestments
  | AlternativeInvestments
  | Deposits
  | Crowdlending
  | CryptoCurrencies
  | Commodities
  | Credits
  | DerivativePositions
  | MarketForecastPositions

export type ProductPositions = Record<ProductType, ProductPosition>
export type PartialProductPositions = Partial<
  Record<ProductType, ProductPosition>
>

export interface EntitySummary {
  id: string
  name: string
  origin: EntityOrigin
}

export interface GlobalPosition {
  id: string
  entity: EntitySummary
  date: string
  products: ProductPositions
  source: DataSource
  entity_account_id?: string | null
}

export interface EntitiesPosition {
  positions: Record<string, GlobalPosition[]>
}

export interface PositionQueryRequest {
  entities?: string[]
}

export interface UpdatePositionRequest {
  entity_id?: string | null
  new_entity_name?: string | null
  new_entity_icon_url?: string | null
  net_crypto_entity_details?: {
    provider_asset_id: string
    provider: string
  } | null
  products: PartialProductPositions
  create_investment_txs?: boolean
  discard_transactions_of?: string[]
  entries_added_by_mistake?: string[]
}

export interface ManualTransactionChanges {
  created: string[]
  updated: string[]
  deleted: string[]
}

export interface UpdatePositionResponse {
  entity_id: string
  transactions: ManualTransactionChanges
}

export interface SettleManualDepositRequest {
  entity_id: string
  entry_id: string
  payout_date: string
  interests: number
  retentions: number
  create_investment_tx: boolean
}

export interface SettleManualDepositResponse {
  transactions: ManualTransactionChanges
}

/** A purchase explaining shares of a stock, fund or coin kept by hand. */
export interface ManualPurchasePayload {
  date: string
  shares: number
  price: number
  fees?: number
  // what was paid, when typed rather than shares times price
  amount?: number
  // received without paying for it (coins only): its price is what a unit was
  // worth that day, when known
  received?: boolean
}

export type ShareChangeKind = "TRADE" | "REWARD" | "CORRECTION"

export interface ShareChangePayload {
  kind: ShareChangeKind
  date?: string
  price?: number
  fees?: number
}

export type AmountChangeKind = "CONTRIBUTION" | "CORRECTION"

/** What a larger amount of an alternative investment already saved means. */
export interface AmountChangePayload {
  kind: AmountChangeKind
  date?: string
}

/** Per entry choices sent with a manual position save. */
export interface ManualEntryTxOptions {
  create_transactions?: boolean
  purchases?: ManualPurchasePayload[]
  share_change?: ShareChangePayload
  amount_change?: AmountChangePayload
}

export type HoldingProductType =
  ProductType.STOCK_ETF | ProductType.FUND | ProductType.CRYPTO
// REWARD: coins received without paying for them
export type HoldingTradeKind = "BUY" | "SELL" | "REWARD"

export interface TradeManualPositionRequest {
  entity_id: string
  product_type: HoldingProductType
  entry_id: string
  kind: HoldingTradeKind
  date: string
  shares: number
  price: number
  fees?: number
  preview?: boolean
  // what was paid or received, when typed: kept as it is
  amount?: number
}

export interface TradeManualPositionResponse {
  kind: HoldingTradeKind
  shares: number
  // null when what a coin cost, or is worth, is not known
  initial_investment: number | null
  average_buy_price: number | null
  market_value: number | null
  closes_position: boolean
  realized_gain: number | null
  cost_sold: number | null
  proceeds: number | null
  entry_id: string | null
  transactions: ManualTransactionChanges
}

export interface HoldingLot {
  date: string | null
  shares: number
  cost: number | null
  tx_id: string | null
  received?: boolean
}

export interface HoldingSale {
  date: string
  shares: number
  proceeds: number
  cost: number | null
  tx_id: string | null
}

export interface PurchaseWindow {
  after: string | null
  until: string
  shares: number
}

export interface ManualHoldingLots {
  shares: number
  cost: number | null
  explained_shares: number
  unexplained_shares: number
  unexplained_unit_cost: number | null
  unexplained_cost_estimated: boolean
  excess_shares: number
  cost_mismatch: boolean
  lots: HoldingLot[]
  sales: HoldingSale[]
  transaction_ids: string[]
  first_recorded: string | null
  trades_after: string | null
  purchase_windows: PurchaseWindow[]
}

export interface CompleteManualHistoryRequest {
  entity_id: string
  product_type: HoldingProductType
  entry_id: string
  purchases: ManualPurchasePayload[]
  update_cost?: boolean
  preview?: boolean
}

/** The id a save gave each entry of the product, by the one it had. */
export type SavedEntryIds = Record<string, string>

export interface CompleteManualHistoryResponse {
  explains_everything: boolean
  cost: number | null
  current_cost: number | null
  can_update_cost: boolean
  // the holding's id once saved, which changes when its cost is updated
  entry_id?: string | null
  entry_ids?: SavedEntryIds
  transactions: ManualTransactionChanges
}

/** The close of a stock, ETF, fund or coin on a day, to suggest as a trade
 * price. */
export interface InstrumentPriceSuggestion {
  // the day asked for
  date: string
  // the close used: the day's own, or the last one before it
  quote_date: string
  // per share as held that day, in the currency asked for
  price: number
  currency: string
  quote_price: number
  quote_currency: string
  source: string
  // a price of that day, but not its close
  approximate?: boolean
}

export interface CommodityPriceSuggestion {
  // the day asked for
  date: string
  // the trading day whose price is used: the day's own or the last before it
  quote_date: string
  // per troy ounce, in the currency asked for
  price: number
  currency: string
  unit: WeightUnit
}

export interface CommodityPriceAnswer {
  suggestion: CommodityPriceSuggestion | null
  // false when the price history could not be loaded, which may pass
  available: boolean
  // the first day with a price
  history_from: string | null
}

export interface CommodityPriceQuery {
  type: CommodityType
  date: string
  currency: string
}

export interface InstrumentPriceQuery {
  product_type: HoldingProductType
  date: string
  currency: string
  isin?: string | null
  ticker?: string | null
  name?: string | null
  equity_type?: string | null
  // a coin: who knows it, and by which id
  provider?: string | null
  provider_id?: string | null
}

export interface ManualHoldingTransactions {
  entity_id: string
  entry_id: string
  product_type: HoldingProductType
  transaction_ids: string[]
  // some of its history can still be filled in with purchases
  can_complete_history?: boolean
}

export type DividendSearchStatus = "DONE" | "NOT_IDENTIFIED" | "UNAVAILABLE"

export type SharesCertainty =
  "KNOWN" | "PARTIAL_HISTORY" | "CHANGED_BETWEEN_SAVES"

export type WithholdingEvidence =
  "ENTITY" | "ISSUER" | "CLIENTS" | "PRESS" | "USUAL"

export type WithholdingNote = "W8BEN" | "LOCAL_IBAN"

/** What is withheld for a country, and how that is known. */
export interface WithheldTax {
  country: string
  rate: number
  evidence: WithholdingEvidence
  source: string | null
  note: WithholdingNote | null
  // the days it is withheld on, both included
  since: string | null
  until: string | null
}

/** What is expected to be withheld from a dividend: the country of the issuer
 * takes its part first, and the one of the user from what is left. */
export interface WithholdingEstimate {
  rate: number
  origin: WithheldTax
  // null when both are the same country
  residence: WithheldTax | null
  checked_on: string
}

/** A dividend a hand-kept holding was paid that nobody recorded. */
export interface DividendSuggestion {
  ex_date: string
  // when it was paid, or the ex-date when that is not known
  date: string
  pay_date_known: boolean
  shares: number
  certainty: SharesCertainty
  // as announced
  per_share: number
  per_share_currency: string
  // before anything is withheld
  amount: number
  price: number
  currency: string
  discarded: boolean
  // more than one when only the user can tell which one it was
  withholding: WithholdingEstimate[]
}

export interface ManualDividends {
  status: DividendSearchStatus
  suggestions: DividendSuggestion[]
  already_recorded: number
  // paid before its first save, when nothing says how many shares there were
  unknown_shares: number
  first_recorded: string | null
  searched_since: string | null
  // the percentage withheld from the last one recorded
  retention_rate: number | null
  // that one was as estimated, so the next ones are too
  retention_as_estimated: boolean
  source: string | null
  symbol: string | null
}

export interface NewManualDividend {
  ex_date: string
  date: string
  shares: number
  amount: number
  currency: string
  // null when it is not known
  retentions: number | null
  price?: number
}

interface ManualHoldingRequest {
  entity_id: string
  product_type: HoldingProductType
  entry_id: string
}

export interface RecordManualDividendsRequest extends ManualHoldingRequest {
  dividends: NewManualDividend[]
}

export interface RecordManualDividendsResponse {
  transactions: ManualTransactionChanges
}

export interface DiscardManualDividendRequest extends ManualHoldingRequest {
  ex_date: string
  // false to have it suggested again
  discarded: boolean
}

/** A split that a hand-kept stock or ETF went through and its shares do not
 * show: ``new`` shares for every ``old`` ones. */
export interface SplitSuggestion {
  date: string
  new: number
  old: number
  // what the holding shows now, and what it would once applied
  shares: number
  shares_after: number
  market_value: number
  market_value_after: number
  currency: string
  discarded: boolean
}

export interface ManualSplits {
  suggestions: SplitSuggestion[]
}

export interface ApplyManualSplitRequest extends ManualHoldingRequest {
  date: string
  new: number
  old: number
}

export interface ApplyManualSplitResponse {
  entry_ids: SavedEntryIds
  transactions: ManualTransactionChanges
}

export interface DiscardManualSplitRequest extends ManualHoldingRequest {
  date: string
  // false to have it suggested again
  discarded: boolean
}

export type InvalidTradeReason =
  | "NOT_POSITIVE"
  | "IN_FUTURE"
  | "BEFORE_PURCHASE"
  | "BEFORE_LAST_MOVEMENT"
  | "BEFORE_FIRST_RECORD"
  | "SALE_BEFORE_FIRST_RECORD"
  | "UNCONFIRMED"
  | "BEFORE_EARLIER_HOLDING"
  | "MORE_THAN_HELD"
  | "PURCHASES_EXCEED_SHARES"
  | "OUTSIDE_HISTORY"
  | "EXCEEDS_HISTORY"
  | "NOT_HELD"
  | "REWARD_NOT_ALLOWED"
  | "MISSING_CURRENCY"
  | "RATE_UNAVAILABLE"

export interface InvalidTrade {
  reason: InvalidTradeReason
  date: string | null
  limit: string | null
}

export interface ManualDepositTransaction {
  id: string
  type: string
  date: string
  amount: number
  net_amount: number | null
  retentions: number
  currency: string
  name: string
}
