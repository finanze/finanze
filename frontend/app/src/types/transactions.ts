import { EquityType, FundType, ProductType } from "./position"
import { DataSource, EntityOrigin } from "."

export enum TxType {
  BUY = "BUY",
  SELL = "SELL",
  DIVIDEND = "DIVIDEND",
  RIGHT_ISSUE = "RIGHT_ISSUE",
  RIGHT_SELL = "RIGHT_SELL",
  SUBSCRIPTION = "SUBSCRIPTION",
  SWAP_FROM = "SWAP_FROM",
  SWAP_TO = "SWAP_TO",

  TRANSFER_IN = "TRANSFER_IN",
  TRANSFER_OUT = "TRANSFER_OUT",
  SWITCH_FROM = "SWITCH_FROM",
  SWITCH_TO = "SWITCH_TO",
  SPLIT = "SPLIT",

  INVESTMENT = "INVESTMENT",
  REPAYMENT = "REPAYMENT",
  INTEREST = "INTEREST",

  FEE = "FEE",

  // coins received without paying for them, as staking or an airdrop
  REWARD = "REWARD",

  INFLOW = "INFLOW",
  OUTFLOW = "OUTFLOW",
}

export const ACCOUNT_MOVEMENT_TX_TYPES: TxType[] = [
  TxType.INFLOW,
  TxType.OUTFLOW,
]

export const LABELABLE_TX_TYPES: TxType[] = [
  TxType.INFLOW,
  TxType.OUTFLOW,
  TxType.INTEREST,
  TxType.FEE,
]

export enum LabelOrigin {
  MANUAL = "MANUAL",
  RULE = "RULE",
  EXTERNAL = "EXTERNAL",
}

export interface TxLabel {
  label_id: string
  origin: LabelOrigin
  rule_id?: string | null
  provider?: string | null
  confidence?: number | null
}

// Base transaction interface
export interface BaseTx {
  id: string
  ref: string
  name: string
  amount: number
  currency: string
  type: TxType
  date: string
  entity: {
    id: string
    name: string
    origin: EntityOrigin
  }
  source: DataSource
  product_type: ProductType
}

// Base investment transaction interface
export type BaseInvestmentTx = BaseTx

// Account transaction interface
export interface TransferPair {
  tx_id: string
  entity_id?: string | null
  rule_id?: string | null
}

export interface AccountTx extends BaseTx {
  fees: number
  retentions: number
  retentions_estimated?: boolean
  interest_rate?: number
  avg_balance?: number
  net_amount?: number
  counterparty?: string | null
  iban?: string | null
  linked_tx?: string | null
  labels?: TxLabel[] | null
  labels_locked?: boolean
  transfer_pair?: TransferPair | null
}

// Stock transaction interface
export interface StockTx extends BaseInvestmentTx {
  net_amount: number
  isin?: string
  shares: number | null
  price: number
  split_ratio?: number | null
  fees: number
  ticker?: string
  market?: string
  retentions?: number
  order_date?: string
  linked_tx?: string
  equity_type?: EquityType
}

export interface CryptoCurrencyTx extends BaseInvestmentTx {
  net_amount: number
  currency_amount: number
  price: number
  fees: number
  symbol: string
  contract_address?: string
  retentions?: number
  order_date?: string
}

export interface MarketForecastTx extends BaseInvestmentTx {
  net_amount: number
  size: number
  price: number
  fees: number
  symbol: string
  retentions?: number
  order_date?: string
}

// Fund transaction interface
export interface FundTx extends BaseInvestmentTx {
  net_amount: number
  isin: string
  shares: number | null
  price: number
  split_ratio?: number | null
  market: string
  fees: number
  retentions?: number
  order_date?: string
  fund_type?: FundType
}

export interface FundPortfolioTx extends BaseInvestmentTx {
  fees: number
  portfolio_name: string
  iban?: string
}

// Factoring transaction interface
export interface FactoringTx extends BaseInvestmentTx {
  net_amount: number
  fees: number
  retentions: number
}

// Real state crowdfunding transaction interface
export interface RealEstateCFTx extends BaseInvestmentTx {
  net_amount: number
  fees: number
  retentions: number
  retentions_estimated?: boolean
}

// Alternative investment transaction interface
export interface AlternativeTx extends BaseInvestmentTx {
  net_amount: number
  fees: number
  retentions: number
  retentions_estimated?: boolean
}

// Deposit transaction interface
export interface DepositTx extends BaseInvestmentTx {
  net_amount: number
  fees: number
  retentions: number
}

export interface ManualTransactionBasePayload {
  id: string
  ref: string
  name: string
  amount: number
  currency: string
  type: TxType
  date: string
  entity_id: string
  source: DataSource
  product_type: ProductType
  // a new buy or sale of a stock or fund kept by hand also changes it
  update_position?: boolean
  // a new share count of such a buy or sale also changes the holding
  adjust_position?: boolean
}

export interface ManualAccountTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.ACCOUNT
  fees?: number
  retentions?: number
  interest_rate?: number
  avg_balance?: number
  counterparty?: string
  iban?: string
  labels?: string[]
  external_labeling?: boolean
  balance_account_id?: string
}

export interface ManualStockTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.STOCK_ETF
  ticker?: string
  isin?: string
  shares: number | null
  price: number
  split_ratio?: number
  fees?: number
  retentions?: number | null
  market?: string
  order_date?: string
}

export interface ManualFundTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.FUND
  isin: string
  shares: number | null
  price: number
  split_ratio?: number
  fees?: number
  retentions?: number | null
  market?: string
  order_date?: string
}

export interface ManualFundPortfolioTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.FUND_PORTFOLIO
  portfolio_name: string
  fees?: number
  iban?: string
}

export interface ManualFactoringTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.FACTORING
  fees?: number
  retentions?: number
}

export interface ManualRealEstateTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.REAL_ESTATE_CF
  fees?: number
  retentions?: number
}

export interface ManualAlternativeTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.ALTERNATIVE
  fees?: number
  retentions?: number
}

export interface ManualDepositTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.DEPOSIT
  fees?: number
  retentions?: number
}

export interface ManualCryptoCurrencyTransactionPayload extends ManualTransactionBasePayload {
  product_type: ProductType.CRYPTO
  symbol: string
  currency_amount: number
  price: number
  fees?: number
  retentions?: number
  order_date?: string
  contract_address?: string
}

export type ManualTransactionPayload =
  | ManualAccountTransactionPayload
  | ManualStockTransactionPayload
  | ManualFundTransactionPayload
  | ManualFundPortfolioTransactionPayload
  | ManualFactoringTransactionPayload
  | ManualRealEstateTransactionPayload
  | ManualAlternativeTransactionPayload
  | ManualDepositTransactionPayload
  | ManualCryptoCurrencyTransactionPayload

// Transactions container
export interface Transactions {
  investment?: BaseInvestmentTx[]
  account?: AccountTx[]
}

type Tx = AccountTx &
  StockTx &
  CryptoCurrencyTx &
  MarketForecastTx &
  FundTx &
  FactoringTx &
  RealEstateCFTx &
  AlternativeTx &
  DepositTx

// Transaction query result
export interface TransactionsResult {
  transactions: Tx[]
}

// Transaction query request
export interface TransactionQueryRequest {
  page?: number
  limit?: number
  entities?: string[]
  product_types?: ProductType[]
  from_date?: string
  to_date?: string
  types?: TxType[]
  historic_entry_id?: string
  labels?: string[]
  excluded_labels?: string[]
  unlabeled?: boolean
  search?: string
  ids?: string[]
  // "<product type>:<asset key>" of a stock or fund kept by hand
  holding?: string
}
