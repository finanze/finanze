import {
  WeightUnit,
  CommodityType,
  LoanType,
  InterestType,
  EntitiesPosition,
  ProductType,
  GlobalPosition,
  CryptoCurrencyType,
} from "./position"
import {
  ContributionTargetType,
  ContributionTargetSubtype,
} from "./contributions"
import type {
  AutoUpdateActionResult,
  AutoUpdateCheckResult,
  AutoUpdateErrorInfo,
  AutoUpdateInfo,
  AutoUpdateProgressInfo,
} from "./release"
import { Transactions } from "./transactions"
import type { AccountAssetConfig } from "./accountExclusions"
import type { RentalAnalysis, RentalTax } from "./rental"

export enum EntityStatus {
  CONNECTED = "CONNECTED",
  DISCONNECTED = "DISCONNECTED",
  REQUIRES_LOGIN = "REQUIRES_LOGIN",
}

export enum EntityType {
  FINANCIAL_INSTITUTION = "FINANCIAL_INSTITUTION",
  CRYPTO_WALLET = "CRYPTO_WALLET",
  CRYPTO_EXCHANGE = "CRYPTO_EXCHANGE",
  MARKET_FORECAST_PLATFORM = "MARKET_FORECAST_PLATFORM",
  COMMODITY = "COMMODITY",
}

export enum EntityOrigin {
  MANUAL = "MANUAL",
  NATIVE = "NATIVE",
  EXTERNALLY_PROVIDED = "EXTERNALLY_PROVIDED",
  INTERNAL = "INTERNAL",
}

export enum DataSource {
  REAL = "REAL",
  SHEETS = "SHEETS",
  MANUAL = "MANUAL",
}

export enum AddressSource {
  DERIVED = "DERIVED",
  MANUAL = "MANUAL",
}

export enum ScriptType {
  P2PKH = "p2pkh",
  P2SH_P2WPKH = "p2sh-p2wpkh",
  P2WPKH = "p2wpkh",
  P2TR = "p2tr",
}

export interface HDAddress {
  address: string
  index: number
  change: number
  path: string
  pubkey: string
}

export interface HDWallet {
  xpub: string
  addresses: HDAddress[]
  script_type: ScriptType
  coin_type: string
}

export interface CryptoWalletConnection {
  id: string
  entity_id: string
  addresses: string[]
  name: string
  address_source: AddressSource
  hd_wallet: HDWallet | null
}

export interface EntityAccountInfo {
  id: string
  name: string | null
  status: EntityStatus
}

export interface Entity {
  id: string
  name: string
  type: EntityType
  origin: EntityOrigin
  natural_id: string
  icon_url?: string | null
  status?: EntityStatus
  features: Feature[]
  transaction_kinds?: TransactionKind[] | null
  credentials_template?: Record<string, string>
  setup_login_type?: EntitySetupLoginType
  session_category?: EntitySessionCategory
  pin?: PinDetails
  connected?: CryptoWalletConnection[]
  last_fetch: Record<Feature, string>
  required_external_integrations?: string[]
  external_entity_id?: string | null
  provider?: string | null
  virtual_features: Record<Feature, string>
  natively_supported_products?: ProductType[] | null
  fetchable?: boolean
  allows_hd_wallet?: boolean | null
  accounts?: EntityAccountInfo[]
  internal_features?: InternalFeature[]
}

export enum InternalFeature {
  TWO_FACTOR_OLD_TXS = "TWO_FACTOR_OLD_TXS",
  REMEMBER_DEVICE = "REMEMBER_DEVICE",
}

export enum FetchStage {
  MAIN = "MAIN",
  TWO_FACTOR_OLD_TXS = "TWO_FACTOR_OLD_TXS",
}

export enum OldTxsRequirement {
  MAIN_DEVICE_SIGNATURE = "MAIN_DEVICE_SIGNATURE",
}

export enum EntitySessionCategory {
  // No session requiring human action to re-create or minutes-long session
  NONE = "NONE",
  // Little hours-long session
  SHORT = "SHORT",
  // Some days-long session
  MEDIUM = "MEDIUM",
  // No session, renewable or weeks-long session
  UNDEFINED = "UNDEFINED",
}

export enum PinChannel {
  SMS = "SMS",
  EMAIL = "EMAIL",
  APP = "APP",
}

export interface PinDetails {
  positions: number
  channel?: PinChannel
  pattern?: string | null
}

export enum EntitySetupLoginType {
  MANUAL = "MANUAL",
  AUTOMATED = "AUTOMATED",
}

export enum CredentialType {
  ID = "ID",
  USER = "USER",
  PASSWORD = "PASSWORD",
  PIN = "PIN",
  PHONE = "PHONE",
  EMAIL = "EMAIL",
  API_TOKEN = "API_TOKEN",
  INTERNAL = "INTERNAL",
  INTERNAL_TEMP = "INTERNAL_TEMP",
}

export type TransactionKind = "ACCOUNT" | "INVESTMENT"

export type Feature =
  "POSITION" | "AUTO_CONTRIBUTIONS" | "TRANSACTIONS" | "HISTORIC"

export interface AuthRequest {
  username: string
  password?: string
  guest?: boolean
  remember?: boolean
}

export enum AuthResultCode {
  SUCCESS = "SUCCESS",
  INVALID_CREDENTIALS = "INVALID_CREDENTIALS",
  USER_NOT_FOUND = "USER_NOT_FOUND",
  UNEXPECTED_ERROR = "UNEXPECTED_ERROR",
  REGION_RESTRICTED = "REGION_RESTRICTED",
}

export interface ChangePasswordRequest {
  username: string
  oldPassword: string
  newPassword: string
}

export interface ChangeUsernameRequest {
  username: string
}

export interface User {
  id: string
  username: string
  path: string
}

export enum FFStatus {
  ON = "ON",
  OFF = "OFF",
}

export type FFValue = FFStatus | string

export type FeatureFlags = Record<string, FFValue>

export enum CloudRole {
  BASIC = "BASIC",
  PLUS = "PLUS",
}

export interface CloudAuthToken {
  access_token: string
  refresh_token: string
  token_type: string
  expires_at: number
}

export interface CloudAuthData {
  role: CloudRole
  permissions: string[]
  email: string
  token: CloudAuthToken
}

export interface CloudAuthRequest {
  token: CloudAuthToken | null
}

export interface CloudAuthResponse {
  role: CloudRole
  permissions: string[]
}

export enum BackupFileType {
  DATA = "DATA",
}

export enum BackupMode {
  OFF = "OFF",
  AUTO = "AUTO",
  MANUAL = "MANUAL",
}

export enum SyncStatus {
  SYNC = "SYNC",
  PENDING = "PENDING",
  CONFLICT = "CONFLICT",
  OUTDATED = "OUTDATED",
  OUTDATED_APP = "OUTDATED_APP",
  MISSING = "MISSING",
}

export interface BackupInfo {
  id: string
  protocol: number
  date: string
  type: BackupFileType
  size: number
  schema_revision?: number | null
  schema_hash?: string | null
}

export interface FullBackupInfo {
  local: BackupInfo | null
  remote: BackupInfo | null
  status: SyncStatus
  has_local_changes: boolean
  last_update: string
}

export interface FullBackupsInfo {
  pieces: Record<BackupFileType, FullBackupInfo>
}

export interface BackupSyncResult {
  pieces: Record<BackupFileType, FullBackupInfo>
}

export interface UploadBackupRequest {
  types: BackupFileType[]
  force?: boolean
}

export interface ImportBackupRequest {
  types: BackupFileType[]
  password?: string
  force?: boolean
  initialize?: boolean
}

export interface BackupSettings {
  mode: BackupMode
}

export interface StatusResponse {
  status: "LOCKED" | "UNLOCKED"
  lastLogged?: string | null
  pendingRegister?: boolean
  apiSession?: boolean
  usernameChangeAllowed?: boolean
  user?: User | null
  server: {
    version: string
    platform_type: PlatformType
    platform_version?: string | null
    options: BackendOptions
  }
  features: FeatureFlags
}

export interface LoginRequest {
  entity: string
  credentials: Record<string, string>
  code?: string
  processId?: string
  token?: string
  entityAccountId?: string
  accountName?: string
  rememberDevice?: boolean
}

export interface FetchRequest {
  entity?: string
  features: Feature[]
  credentials?: Record<string, string>
  code?: string
  processId?: string
  token?: string
  avoidNewLogin?: boolean
  deep?: boolean
  twoFactorOldTxs?: boolean
  stage?: FetchStage
  entityAccountId?: string
}

export enum LoginConfirmationType {
  IN_APP = "IN_APP",
  AUTHENTICATOR = "AUTHENTICATOR",
  CHALLENGE = "CHALLENGE",
}

export enum ChallengeType {
  RECAPTCHA = "RECAPTCHA",
  AWSWAF = "AWSWAF",
}

export interface LoginResponse {
  code: LoginResultCode
  processId?: string
  confirmationType?: LoginConfirmationType
  challengeType?: ChallengeType
  details?: {
    challengeDomain?: string
    wait?: number
    pinLength?: number
    [key: string]: any
  }
  entityAccountId?: string
}

export interface IncompleteFetch {
  entity: string
  affected: string[]
  last_complete: string | null
}

export interface FetchResponse {
  code: FetchResultCode
  confirmationType?: LoginConfirmationType
  details?: {
    wait?: number
    processId?: string
    challengeType?: ChallengeType
    challengeDomain?: string
    credentials?: Record<string, string>
    failedFeatures?: Feature[]
    failedProducts?: ProductType[]
    blocked?: boolean
    completedFeatures?: Feature[]
    stage?: FetchStage
    message?: string | null
    pinLength?: number
    pinChannel?: PinChannel
    oldTxsRequirement?: OldTxsRequirement
    oldTxsFetchedUntil?: string
    incomplete?: IncompleteFetch[]
  }
}

export interface UpdateTrackedResult {
  hadTracked: boolean
  changed: boolean
  changedEntities: string[]
  throttled?: boolean
}

export enum ImportErrorType {
  SHEET_NOT_FOUND = "SHEET_NOT_FOUND",
  MISSING_FIELD = "MISSING_FIELD",
  VALIDATION_ERROR = "VALIDATION_ERROR",
  UNEXPECTED_COLUMN = "UNEXPECTED_COLUMN",
  UNEXPECTED_ERROR = "UNEXPECTED_ERROR",
  DUPLICATED = "DUPLICATED",
}

export interface ImportError {
  type: ImportErrorType
  entry: string
  detail?:
    | {
        field: string
        value: string
      }[]
    | string[]
  row?: string[]
}

export interface ImportedData {
  positions?: Array<GlobalPosition>
  transactions?: Transactions
}

export interface AIImportMetadata {
  provider: string
  model: string
  rows: number
  requests: number
  pages?: number | null
  images: boolean
}

export interface ImportResult {
  code: ImportResultCode
  data?: any
  errors?: ImportError[]
  previewToken?: string
  ai?: AIImportMetadata
  detail?: string
}

export interface EntitiesResponse {
  entities: Entity[]
}

export enum LoginResultCode {
  // Success
  CREATED = "CREATED",
  RESUMED = "RESUMED",

  // Cooldown
  COOLDOWN = "COOLDOWN",

  // Flow deferral
  CODE_REQUESTED = "CODE_REQUESTED",
  MANUAL_LOGIN = "MANUAL_LOGIN",

  // Flow not completed (expected)
  NOT_LOGGED = "NOT_LOGGED",

  // Bad user input
  INVALID_CODE = "INVALID_CODE",
  INVALID_CREDENTIALS = "INVALID_CREDENTIALS",

  // Other unexpected-unsuccessful-controlled results
  CURRENTLY_UNAVAILABLE = "CURRENTLY_UNAVAILABLE",
  BLOCKED = "BLOCKED",

  // Not setup
  NO_CREDENTIALS_AVAILABLE = "NO_CREDENTIALS_AVAILABLE",

  // Error
  LOGIN_REQUIRED = "LOGIN_REQUIRED",
  UNEXPECTED_ERROR = "UNEXPECTED_LOGIN_ERROR",
}

export enum FetchResultCode {
  // Success
  COMPLETED = "COMPLETED",
  PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED",

  // Cooldown
  COOLDOWN = "COOLDOWN",

  // Bad user input
  FEATURE_NOT_SUPPORTED = "FEATURE_NOT_SUPPORTED",

  // External entities
  LINK_EXPIRED = "LINK_EXPIRED",
  NO_SHARED_ACCOUNTS = "NO_SHARED_ACCOUNTS",
  REMOTE_FAILED = "REMOTE_FAILED",
  INCOMPLETE_DATA = "INCOMPLETE_DATA",

  // Login related codes
  CODE_REQUESTED = "CODE_REQUESTED",
  MANUAL_LOGIN = "MANUAL_LOGIN",
  NOT_LOGGED = "NOT_LOGGED",
  INVALID_CODE = "INVALID_CODE",
  INVALID_CREDENTIALS = "INVALID_CREDENTIALS",
  NO_CREDENTIALS_AVAILABLE = "NO_CREDENTIALS_AVAILABLE",
  NOT_CONNECTED = "NOT_CONNECTED",
  LOGIN_REQUIRED = "LOGIN_REQUIRED",
  CURRENTLY_UNAVAILABLE = "CURRENTLY_UNAVAILABLE",
  BLOCKED = "BLOCKED",
  UNEXPECTED_LOGIN_ERROR = "UNEXPECTED_LOGIN_ERROR",
}

export enum ImportResultCode {
  // Success
  COMPLETED = "COMPLETED",

  // Failure
  UNSUPPORTED_FILE_FORMAT = "UNSUPPORTED_FILE_FORMAT",
  PDF_NO_TEXT_LAYER = "PDF_NO_TEXT_LAYER",
  NO_TABLE_FOUND = "NO_TABLE_FOUND",
  INVALID_TEMPLATE = "INVALID_TEMPLATE",
  PREVIEW_EXPIRED = "PREVIEW_EXPIRED",

  // AI extraction
  AI_UNAVAILABLE = "AI_UNAVAILABLE",
  AI_VISION_UNSUPPORTED = "AI_VISION_UNSUPPORTED",
  AI_EXTRACTION_EMPTY = "AI_EXTRACTION_EMPTY",
  AI_FILE_TOO_LARGE = "AI_FILE_TOO_LARGE",

  // Import not configured
  DISABLED = "DISABLED",
}

export interface Settings {
  general: {
    defaultCurrency: string
    defaultCommodityWeightUnit: string
    editMode: EditMode
    taxResidenceCountry?: string | null
  }
  export?: {
    sheets?: {
      globals?: {
        spreadsheetId?: string
        datetimeFormat?: string
        dateFormat?: string
      }
      position?: any[]
      contributions?: any[]
      transactions?: any[]
      historic?: any[]
    }
  }
  importing?: {
    sheets?: {
      globals?: {
        spreadsheetId?: string
        datetimeFormat?: string
        dateFormat?: string
      }
      position?: any[]
      transactions?: any[]
    }
  }
  assets: {
    accounts?: AccountAssetConfig
    crypto: {
      stablecoins: string[]
      hideUnknownTokens: boolean
    }
  }
}

export enum PlatformType {
  WINDOWS = "windows",
  MAC = "mac",
  LINUX = "linux",
  WEB = "web",
  IOS = "ios",
  ANDROID = "android",
}

export interface PlatformInfo {
  type: PlatformType
  arch?: string
  osVersion?: string
  electronVersion?: string
  chromiumVersion?: string | null
  nodeVersion?: string | null
  webViewVersion?: string | null
  unsupportedWebView?: boolean
}

export type ThemeMode = "light" | "dark" | "system"

export enum DataDisplayMode {
  NONE = "NONE",
  PRIVATE = "PRIVATE",
}

export interface AboutAppInfo {
  appName: string
  version: string
  author?: string | null
  repository?: string | null
  homepage?: string | null
}

export type BackendLogLevel =
  "NONE" | "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL"

export interface BackendStartOptions {
  dataDir?: string
  port?: number
  logLevel?: BackendLogLevel
  logDir?: string
  logFile?: string
  logFileLevel?: BackendLogLevel
  thirdPartyLogLevel?: BackendLogLevel
}

export interface BackendRuntimeArgs {
  port: number
  logLevel: BackendLogLevel
  dataDir?: string
  logDir?: string
  logFileLevel?: BackendLogLevel
  thirdPartyLogLevel?: BackendLogLevel
}

export interface BackendOptions extends BackendStartOptions {}

export type BackendState =
  "stopped" | "starting" | "running" | "stopping" | "error"

export interface BackendErrorInfo {
  message: string
  stack?: string | null
  code?: string | number | null
}

export interface BackendStatus {
  state: BackendState
  pid: number | null
  args: BackendRuntimeArgs | null
  startedAt: number | null
  exitedAt: number | null
  error: BackendErrorInfo | null
  output: string | null
}

export interface BackendActionResult {
  success: boolean
  status: BackendStatus
  error?: BackendErrorInfo
}

export type ExchangeRates = Record<string, Record<string, number>>

export interface FinanzeConfig {
  backend?: BackendStartOptions
  serverUrl?: string
}

export interface CreateCryptoWalletRequest {
  entityId: string
  name: string
  addresses: string[]
  source: AddressSource
  xpub?: string | null
  script_type?: ScriptType | null
  includeWalletTokens?: boolean
}

export interface UpdateCryptoWalletConnectionRequest {
  id: string
  name: string
}

export interface CryptoWalletConnectionResult {
  failed?: Record<string, string>
}

export interface DerivedAddress {
  index: number
  path: string
  address: string
  pubkey: string
  change: number
  balance: number
}

export interface DerivedAddressesResult {
  key_type: string
  script_type: string
  coin: string
  base_path: string
  receiving: DerivedAddress[]
  change: DerivedAddress[]
}

export interface WalletAddressesResponse {
  id: string
  name: string
  address_source: AddressSource
  hd_wallet: {
    xpub: string
    script_type: string
    coin_type: string
    receiving: DerivedAddress[]
    change: DerivedAddress[]
  } | null
}

export interface DeriveCryptoAddressesRequest {
  xpub: string
  network: string
  script_type?: string | null
  range?: number
}

declare global {
  interface Window {
    platform: PlatformInfo
    ipcAPI?: {
      apiUrl: () => Promise<{ url: string; custom: boolean }>
      changeThemeMode: (mode: ThemeMode) => void
      showAbout: () => void
      getAboutInfo: () => Promise<AboutAppInfo>
      getLocaleCountryCode?: () => Promise<string>
      requestExternalLogin: (
        id: string,
        request?: any,
      ) => Promise<{ success: boolean }>
      startBackend: (
        options?: BackendStartOptions,
      ) => Promise<BackendActionResult>
      stopBackend: () => Promise<BackendActionResult>
      restartBackend: () => Promise<BackendActionResult>
      getBackendStatus: () => Promise<BackendStatus>
      selectDirectory: (initialPath?: string) => Promise<string | null>
      selectFile?: (options?: {
        title?: string
        extensions?: string[]
      }) => Promise<string | null>
      showItemInFolder?: (path: string) => Promise<void>
      onBackendStatusChange: (
        callback: (status: BackendStatus) => void,
      ) => () => void
      onCompletedExternalLogin: (
        callback: (
          id: string,
          result: {
            success: boolean
            credentials: Record<string, string>
          },
        ) => void,
      ) => void
      requestChallengeWindow: (
        siteKey: string,
        domain: string,
      ) => Promise<{ success: boolean }>
      onChallengeCompleted: (
        callback: (token: string | null) => void,
      ) => () => void
      checkForUpdates: () => Promise<AutoUpdateCheckResult>
      downloadUpdate: () => Promise<AutoUpdateActionResult>
      quitAndInstall: () => Promise<AutoUpdateActionResult>
      setTelemetryConsent: (consent: {
        errorReporting: boolean
        installId?: string
      }) => Promise<void>
      onCheckingForUpdate: (callback: () => void) => () => void
      onUpdateAvailable: (
        callback: (info: AutoUpdateInfo) => void,
      ) => () => void
      onUpdateNotAvailable: (
        callback: (info: AutoUpdateInfo) => void,
      ) => () => void
      onUpdateDownloaded: (
        callback: (info: AutoUpdateInfo) => void,
      ) => () => void
      onDownloadProgress: (
        callback: (progress: AutoUpdateProgressInfo) => void,
      ) => () => void
      onUpdateError: (
        callback: (error: AutoUpdateErrorInfo) => void,
      ) => () => void
      onOAuthCallback: (
        callback: (tokens: {
          access_token: string
          refresh_token: string
          type?: string
        }) => void,
      ) => () => void

      onOAuthCallbackError: (
        callback: (payload: {
          error: string
          error_description: string | null
          error_code: string | null
        }) => void,
      ) => () => void

      onOAuthCallbackCode: (
        callback: (payload: { code: string }) => void,
      ) => () => void

      onOAuthCallbackUrl: (
        callback: (payload: { url: string }) => void,
      ) => () => void

      onExternalCompleteUrl: (
        callback: (payload: { url: string }) => void,
      ) => () => void

      onIntegrationCompleteUrl: (
        callback: (payload: { url: string }) => void,
      ) => () => void
    }
  }
}

export interface CommodityRegister {
  name: string
  amount: number
  unit: WeightUnit
  type: CommodityType
  initial_investment?: number | null
  average_buy_price?: number | null
  currency?: string | null
  purchase_date?: string | null
  // the saved piece an entry keeps; left out for a new piece
  piece_key?: string | null
}

export interface SaveCommodityRequest {
  registers: CommodityRegister[]
}

export enum ExternalIntegrationType {
  CRYPTO_PROVIDER = "CRYPTO_PROVIDER",
  DATA_SOURCE = "DATA_SOURCE",
  ENTITY_PROVIDER = "ENTITY_PROVIDER",
  CRYPTO_MARKET_PROVIDER = "CRYPTO_MARKET_PROVIDER",
  AI_PROVIDER = "AI_PROVIDER",
}

export enum ExternalIntegrationStatus {
  ON = "ON",
  OFF = "OFF",
  EXPIRED = "EXPIRED",
}

export interface ExternalIntegration {
  id: string
  name: string
  status: ExternalIntegrationStatus
  type: ExternalIntegrationType
  available: boolean
  payload_schema?: Record<string, string> | null
  optional_fields?: string[] | null
  family?: ExternalIntegrationFamily | null
  platforms?: IntegrationPlatform[] | null
}

export interface ExternalIntegrationFamily {
  id: string
  name: string
}

export type IntegrationPlatform = "DESKTOP" | "SELF_HOSTED" | "MOBILE"

export interface ExternalIntegrations {
  integrations: ExternalIntegration[]
}

export interface ExternalIntegrationDeviceAuthorization {
  flow_id: string
  user_code: string
  verification_uri: string
  expires_in: number
  interval: number
}

export interface ExternalIntegrationConnectionResult {
  link?: string | null
  device?: ExternalIntegrationDeviceAuthorization | null
}

export enum ExternalIntegrationConnectionStatus {
  PENDING = "PENDING",
  CONNECTED = "CONNECTED",
}

export interface ExternalIntegrationConnectionPoll {
  status: ExternalIntegrationConnectionStatus
  interval?: number | null
}

export interface CompleteIntegrationOAuthRequest {
  state: string
  code?: string | null
  error?: string | null
  client_id?: string | null
}

export enum ExternalEntityStatus {
  UNLINKED = "UNLINKED",
  LINKED = "LINKED",
  ORPHAN = "ORPHAN",
}

export interface ExternalEntity {
  id: string
  entity_id: string
  status: ExternalEntityStatus
  provider: string
  date: string
  provider_instance_id: string
  payload?: Record<string, any> | null
}

export interface ProviderExternalEntityDetails {
  id: string
  name: string
  bic: string
  type: EntityType
  icon?: string | null
  psu_types?: string[] | null
}

export interface ExternalEntityCandidates {
  entities: ProviderExternalEntityDetails[]
}

export enum ExternalEntitySetupResponseCode {
  ALREADY_LINKED = "ALREADY_LINKED",
  CONTINUE_WITH_LINK = "CONTINUE_WITH_LINK",
}

export enum ExternalEntityPsuType {
  PERSONAL = "personal",
  BUSINESS = "business",
}

export interface ExternalEntityConnectionResult {
  id?: string | null
  code: ExternalEntitySetupResponseCode
  link?: string | null
  provider_instance_id?: string | null
  payload?: any
}

export interface ConnectExternalEntityRequest {
  institution_id?: string | null
  external_entity_id?: string | null
  provider?: string | null
  relink?: boolean
  completion_url?: string | null
  psu_type?: ExternalEntityPsuType | null
}

export interface GoogleIntegrationCredentials {
  client_id: string
  client_secret: string
}

export interface EtherscanIntegrationData {
  api_key: string
}

export interface ZerionIntegrationData {
  api_key: string
}

export interface GoCardlessIntegrationCredentials {
  secret_id: string
  secret_key: string
}

export interface EnableBankingIntegrationCredentials {
  application_id: string
  private_key: string
}

export enum FlowType {
  EARNING = "EARNING",
  EXPENSE = "EXPENSE",
}

export enum FlowStatus {
  ACTIVE = "ACTIVE",
  DISABLED = "DISABLED",
  COMPLETED = "COMPLETED",
}

export enum FlowFrequency {
  DAILY = "DAILY",
  WEEKLY = "WEEKLY",
  BIWEEKLY = "BIWEEKLY",
  SEMIMONTHLY = "SEMIMONTHLY",
  MONTHLY = "MONTHLY",
  EVERY_TWO_MONTHS = "EVERY_TWO_MONTHS",
  QUARTERLY = "QUARTERLY",
  EVERY_FOUR_MONTHS = "EVERY_FOUR_MONTHS",
  SEMIANNUALLY = "SEMIANNUALLY",
  YEARLY = "YEARLY",
}

export interface PeriodicFlow {
  id?: string
  name: string
  amount: number
  flow_type: FlowType
  frequency: FlowFrequency
  category?: string
  enabled: boolean
  since: string
  until?: string
  currency: string
  icon?: string
  linked?: boolean
  real_estate_flow?: {
    flow_subtype: string
    linked_loan_hash?: string | null
  } | null
  next_date?: string
  max_amount?: number
  label_id?: string | null
}

export interface PendingFlow {
  id: string
  name: string
  amount: number
  flow_type: FlowType
  category?: string
  status: FlowStatus
  status_changed_at?: string | null
  date?: string
  currency: string
  icon?: string
}

export interface CreatePeriodicFlowRequest {
  name: string
  amount: number
  flow_type: FlowType
  frequency: FlowFrequency
  category?: string
  enabled: boolean
  since: string
  until?: string
  currency: string
  icon?: string
  max_amount?: number
  label_id?: string | null
}

export interface UpdatePeriodicFlowRequest {
  id: string
  name: string
  amount: number
  flow_type: FlowType
  frequency: FlowFrequency
  category?: string
  enabled: boolean
  since: string
  until?: string
  currency: string
  icon?: string
  max_amount?: number
  label_id?: string | null
}

export interface CreatePendingFlowRequest {
  name: string
  amount: number
  flow_type: FlowType
  category?: string
  status: FlowStatus
  date?: string
  currency: string
  icon?: string
}

export interface UpdatePendingFlowRequest {
  id: string
  name: string
  amount: number
  flow_type: FlowType
  category?: string
  status: FlowStatus
  date?: string
  currency: string
  icon?: string
}

export interface SettlePendingFlowRequest {
  flow_id: string
  account_id: string
}

export enum FlowSortField {
  AMOUNT = "amount",
  DATE = "date",
}

export enum SortOrder {
  ASC = "asc",
  DESC = "desc",
}

export interface PendingFlowsQuery {
  status?: FlowStatus[]
  flow_type?: FlowType
  category?: string[]
  sort_by?: FlowSortField
  order?: SortOrder
  page?: number
  limit?: number
  stats?: boolean
  categories?: boolean
}

export interface FlowCategoryStat {
  category: string | null
  name: string | null
  amounts: Record<string, number>
}

export interface FlowTypeStat {
  totals: Record<string, number>
  by_category: FlowCategoryStat[]
  count: number
}

export interface PendingFlowStats {
  earning: FlowTypeStat
  expense: FlowTypeStat
}

export interface PendingFlowsPage {
  entries: PendingFlow[]
  total: number
  page: number | null
  limit: number | null
  has_more: boolean
  categories: string[] | null
  stats: PendingFlowStats | null
}

export enum RealEstateFlowSubtype {
  LOAN = "LOAN",
  SUPPLY = "SUPPLY",
  COST = "COST",
  RENT = "RENT",
}

export interface LoanPayload {
  type: LoanType
  loan_amount?: number | null
  interest_rate: number
  euribor_rate?: number | null
  interest_type: InterestType
  fixed_years?: number | null
  fixed_interest_rate?: number | null
  principal_outstanding: number
  monthly_interests?: number | null
}

export interface RentPayload {}

export interface SupplyPayload {
  tax_deductible?: boolean
}

export interface CostPayload {
  tax_deductible?: boolean
}

export type RealEstateFlowPayload =
  LoanPayload | RentPayload | SupplyPayload | CostPayload

export interface RealEstateFlow {
  periodic_flow_id?: string | null
  periodic_flow?: PeriodicFlow | null
  flow_subtype: RealEstateFlowSubtype
  description: string
  payload: RealEstateFlowPayload
  linked_loan_hash?: string | null
  /** Day the debt was typed, once payments have gone by since then. */
  outdated_since?: string | null
}

export interface PurchaseExpense {
  concept: string
  amount: number
  description?: string | null
}

export interface Valuation {
  date: string
  amount: number
  notes?: string | null
  market_value?: boolean
}

export interface Location {
  address?: string | null
  cadastral_reference?: string | null
}

export interface BasicInfo {
  name: string
  is_residence: boolean
  is_rented: boolean
  bathrooms?: number | null
  bedrooms?: number | null
  photo_url?: string | null
}

export interface PurchaseInfo {
  date: string
  price: number
  expenses: PurchaseExpense[]
}

export interface ValuationInfo {
  estimated_market_value: number
  valuations: Valuation[]
  annual_appreciation?: number | null
}

export interface Amortization {
  concept: string
  base_amount: number
  percentage: number
  amount: number
}

export interface RentalData {
  marginal_tax_rate?: number | null
  amortizations: Amortization[]
  vacancy_rate?: number | null
  tax?: RentalTax | null
}

export interface RealEstate {
  id?: string | null
  basic_info: BasicInfo
  currency: string
  location: Location
  purchase_info: PurchaseInfo
  valuation_info: ValuationInfo
  flows: RealEstateFlow[]
  created_at?: string | null
  updated_at?: string | null
  rental_data?: RentalData | null
  analysis?: RentalAnalysis | null
}

export interface CreateRealEstateRequest {
  data: Omit<
    RealEstate,
    "id" | "created_at" | "updated_at" | "basic_info" | "analysis"
  > & {
    basic_info: Omit<BasicInfo, "photo_url">
  }
  photo?: File | null
}

export interface UpdateRealEstateRequest {
  data: RealEstate & {
    remove_unassigned_flows: boolean
  }
  photo?: File | null
}

export interface DeleteRealEstateRequest {
  remove_related_flows: boolean
}

export interface LoanCalculationRequest {
  loan_amount?: number | null
  principal_outstanding?: number | null
  interest_rate: number
  interest_type: InterestType
  euribor_rate?: number | null
  fixed_years?: number | null
  fixed_interest_rate?: number | null
  installment_frequency?: string
  start: string
  end: string
}

export interface LoanCalculationResult {
  current_installment_payment?: number | null
  current_installment_interests?: number | null
  principal_outstanding?: number | null
  installment_date?: string | null
}

export interface EuriborRate {
  period: string
  rate: number
}

export interface EuriborHistory {
  rates: EuriborRate[]
}

// Forecast types
export interface ForecastRequest {
  target_date: string
  entities?: string[]
  avg_annual_market_increase?: number | null
  avg_annual_crypto_increase?: number | null
  avg_annual_commodity_increase?: number | null
  include_real_estate_taxes?: boolean
  interest_withholding_rate?: number | null
}

export interface CashDelta {
  currency: string
  amount: number
}

export interface RealEstateEquityForecast {
  id: string
  equity_now?: number | null
  equity_at_target?: number | null
  principal_outstanding_now?: number | null
  principal_outstanding_at_target?: number | null
  currency: string
}

export interface ForecastResult {
  target_date: string
  positions: EntitiesPosition
  cash_delta: CashDelta[]
  real_estate: RealEstateEquityForecast[]
  crypto_appreciation: number
  commodity_appreciation: number
}

// External entity additional requests
export interface CompleteExternalEntityLinkRequest {
  payload?: Record<string, any> | null
}

export interface DeleteExternalEntityRequest {
  external_entity_id: string
}

export enum InstrumentType {
  STOCK = "STOCK",
  ETF = "ETF",
  MUTUAL_FUND = "MUTUAL_FUND",
}

export interface InstrumentDataRequest {
  type: InstrumentType
  isin?: string | null
  name?: string | null
  ticker?: string | null
}

export interface InstrumentOverview {
  isin?: string | null
  name?: string | null
  currency?: string | null
  symbol?: string | null
  type?: InstrumentType | null
  market?: string | null
  price?: number | null
}

export interface InstrumentInfo {
  name?: string | null
  currency?: string | null
  type: InstrumentType
  price?: number | null
  symbol?: string | null
  isin?: string | null
  issuer?: string | null
}

export interface InstrumentsResponse {
  entries: InstrumentInfo[]
}

export interface CryptoAssetPlatform {
  provider_id: string
  name: string
  contract_address: string
  icon_url?: string | null
  related_entity_id?: string | null
}

export interface CryptoAssetDetails {
  name: string
  symbol: string
  platforms: CryptoAssetPlatform[]
  provider: string
  provider_id: string
  price: Record<string, number>
  icon_url?: string | null
  type: CryptoCurrencyType
}

export interface AvailableCryptoAsset {
  name: string
  symbol: string
  platforms: CryptoAssetPlatform[]
  provider: string
  provider_id: string
}

export interface AvailableCryptoAssetsResult {
  provider: string
  assets: AvailableCryptoAsset[]
  page: number
  limit: number
  total: number
}

// Template system
export enum TemplateType {
  EXPORT = "EXPORT",
  IMPORT = "IMPORT",
}

export enum TemplateFieldType {
  TEXT = "TEXT",
  CURRENCY = "CURRENCY",
  INTEGER = "INTEGER",
  DECIMAL = "DECIMAL",
  DATE = "DATE",
  DATETIME = "DATETIME",
  BOOLEAN = "BOOLEAN",
  ENUM = "ENUM",
}

export interface TemplateField {
  field: string
  type: TemplateFieldType
  name?: string | null
  enum_values?: string[]
  default?: any
}

export interface Template {
  id?: string | null
  name: string
  feature: Feature
  type: TemplateType
  fields: TemplateField[]
  products?: ProductType[] | null
}

export interface TemplateCreateField {
  field: string
  custom_name?: string
  default?: any
}

export interface TemplateUpdateField extends TemplateCreateField {}

export interface TemplateCreatePayload {
  name: string
  feature: Feature
  type: TemplateType
  fields: TemplateCreateField[]
  products?: ProductType[]
}

export interface TemplateUpdatePayload extends TemplateCreatePayload {
  id: string
}

export interface TemplateFeatureField {
  field: string
  key: string
  required: boolean
  type: TemplateFieldType
  enum_values?: string[]
  or_requires?: string[]
  template_type?: TemplateType
  default?: any
  disabled_default: boolean
}

export interface TemplateFeatureDefinition {
  feature: Feature
  fields: TemplateFeatureField[]
  product: ProductType | null
  template_type: TemplateType | null
}

export interface SuggestedTemplateField {
  field: string
  name: string
}

export interface TemplateFieldsSuggestion {
  headers: string[]
  fields: SuggestedTemplateField[]
  number_format?: NumberFormat | null
  date_format?: string | null
  detected_currency?: string | null
  missing_required_fields?: string[]
  matching_templates?: string[]
}

export enum NumberFormat {
  EUROPEAN = "EUROPEAN",
  ENGLISH = "ENGLISH",
}

export enum FileFormat {
  CSV = "CSV",
  TSV = "TSV",
  XLSX = "XLSX",
  HTML = "HTML",
  PDF = "PDF",
}

export interface TemplateConfigPayload {
  id: string
  params?: Record<string, string> | null
}

export interface FileExportRequest {
  format: FileFormat
  number_format: NumberFormat
  feature: Feature
  data?: ProductType[] | null
  datetime_format?: string | null
  date_format?: string | null
  from_date?: string | null
  to_date?: string | null
  template?: TemplateConfigPayload | null
}

export interface EphemeralTemplateFieldPayload {
  field: string
  name?: string | null
  default?: any
}

export interface FileImportRequest {
  feature: Feature
  number_format: NumberFormat
  product: ProductType
  datetime_format?: string | null
  date_format?: string | null
  templateId?: string | null
  templateFields?: EphemeralTemplateFieldPayload[] | null
  templateParams?: Record<string, string> | null
  preview?: boolean
  useAi?: boolean
  aiInstructions?: string | null
  previewToken?: string | null
}

// Money Events
export enum MoneyEventType {
  CONTRIBUTION = "CONTRIBUTION",
  PERIODIC_FLOW = "PERIODIC_FLOW",
  PENDING_FLOW = "PENDING_FLOW",
  MATURITY = "MATURITY",
}

export enum MoneyEventFrequency {
  DAILY = "DAILY",
  WEEKLY = "WEEKLY",
  BIWEEKLY = "BIWEEKLY",
  MONTHLY = "MONTHLY",
  EVERY_TWO_MONTHS = "EVERY_TWO_MONTHS",
  EVERY_FOUR_MONTHS = "EVERY_FOUR_MONTHS",
  QUARTERLY = "QUARTERLY",
  SEMIANNUAL = "SEMIANNUAL",
  YEARLY = "YEARLY",
}

export interface PeriodicContributionDetails {
  target_type: ContributionTargetType
  target_subtype?: ContributionTargetSubtype | null
  target: string
  target_name?: string | null
}

export interface MoneyEvent {
  id?: string | null
  name: string
  amount: number
  currency: string
  date: string
  type: MoneyEventType
  frequency?: MoneyEventFrequency | null
  icon?: string | null
  details?: PeriodicContributionDetails | null
  product_type?: ProductType | null
}

export interface MoneyEventQuery {
  from_date: string
  to_date: string
}

export interface MoneyEvents {
  events: MoneyEvent[]
}

// Auto-refresh configuration
export enum EditMode {
  DRAFT = "DRAFT",
  QUICK = "QUICK",
}
export enum AutoRefreshMode {
  OFF = "OFF",
  NO_2FA = "NO_2FA",
}

export enum AutoRefreshMaxOutdatedTime {
  THREE_HOURS = "THREE_HOURS",
  SIX_HOURS = "SIX_HOURS",
  TWELVE_HOURS = "TWELVE_HOURS",
  DAY = "DAY",
  TWO_DAYS = "TWO_DAYS",
  WEEK = "WEEK",
}

export interface AutoRefreshEntityEntry {
  id: string
}

export interface AutoRefresh {
  mode: AutoRefreshMode
  max_outdated: AutoRefreshMaxOutdatedTime
  entities: AutoRefreshEntityEntry[]
}

export enum TrackedQuotesInterval {
  FIVE_MINUTES = "FIVE_MINUTES",
  THIRTY_MINUTES = "THIRTY_MINUTES",
  ONE_HOUR = "ONE_HOUR",
  FOUR_HOURS = "FOUR_HOURS",
  EIGHT_HOURS = "EIGHT_HOURS",
  DAY = "DAY",
}

export const DEFAULT_TRACKED_QUOTES_INTERVAL = TrackedQuotesInterval.EIGHT_HOURS

export interface TrackedQuotesConfig {
  interval: TrackedQuotesInterval
}

export enum WalletDiscoveryInterval {
  EVERY_UPDATE = "EVERY_UPDATE",
  SIX_HOURS = "SIX_HOURS",
  TWELVE_HOURS = "TWELVE_HOURS",
  DAY = "DAY",
}

export const DEFAULT_WALLET_DISCOVERY_INTERVAL =
  WalletDiscoveryInterval.TWELVE_HOURS

export interface WalletDiscoveryConfig {
  interval: WalletDiscoveryInterval
}

export interface DataConfig {
  autoRefresh: AutoRefresh
  trackedQuotes?: TrackedQuotesConfig
  walletDiscovery?: WalletDiscoveryConfig
}

// Savings Calculations
export enum SavingsPeriodicity {
  MONTHLY = "MONTHLY",
  QUARTERLY = "QUARTERLY",
  YEARLY = "YEARLY",
}

export interface SavingsScenarioRequest {
  id: string
  annual_market_performance: number
  periodic_contribution?: number | null
  target_amount?: number | null
}

export interface SavingsRetirementRequest {
  withdrawal_amount?: number | null
  withdrawal_years?: number | null
}

export interface SavingsCalculationRequest {
  base_amount?: number | null
  years?: number | null
  periodicity: SavingsPeriodicity
  scenarios: SavingsScenarioRequest[]
  retirement?: SavingsRetirementRequest | null
}

export interface SavingsPeriodEntry {
  period_index: number
  contributed: number
  total_contributed: number
  total_invested: number
  revaluation: number
  total_revaluation: number
  balance: number
}

export interface SavingsRetirementPeriodEntry {
  period_index: number
  withdrawal: number
  total_withdrawn: number
  revaluation: number
  balance: number
}

export interface SavingsRetirementResult {
  withdrawal_amount: number
  duration_periods: number
  duration_years: number
  total_withdrawn: number
  periods: SavingsRetirementPeriodEntry[]
}

export interface SavingsScenarioResult {
  scenario_id: string
  annual_market_performance: number
  periodic_contribution: number
  accumulation_periods: SavingsPeriodEntry[]
  total_contributions: number
  total_revaluation: number
  final_balance: number
  retirement?: SavingsRetirementResult | null
}

export interface SavingsCalculationResult {
  scenarios: SavingsScenarioResult[]
}
export interface GetBackupsInfoRequest {
  only_local?: boolean
}
