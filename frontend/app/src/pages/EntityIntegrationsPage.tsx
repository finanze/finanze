import { useAppContext } from "@/context/AppContext"
import { useEntityWorkflow } from "@/context/EntityWorkflowContext"
import { EntityCard } from "@/components/EntityCard"
import { LoginForm } from "@/components/LoginForm"
import { AddWalletForm, AddWalletSubmitData } from "@/components/AddWalletForm"
import { ManageWalletsView } from "@/components/ManageWalletsView"
import { ManageAccountsDialog } from "@/components/ManageAccountsDialog"
import { PinPad } from "@/components/PinPad"
import { ShieldCheck } from "lucide-react"
import { FeatureSelector } from "@/components/FeatureSelector"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { PageTabs, useTabSearchParam } from "@/components/ui/PageTabs"
import { ProvidersTab } from "@/components/integrations/ProvidersTab"
import { useI18n } from "@/i18n"
import { motion, AnimatePresence } from "framer-motion"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { useState, useEffect, useRef, type ReactNode } from "react"
import { useLocation, useNavigate } from "react-router-dom"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card"
import { Badge } from "@/components/ui/Badge"
import {
  Popover,
  PopoverTrigger,
  PopoverContent,
} from "@/components/ui/Popover"
import {
  AlertCircle,
  Blocks,
  ChevronDown,
  ExternalLink,
  Landmark,
  MoreHorizontal,
  Settings,
  Wallet,
  Smartphone,
  Bitcoin,
  X,
} from "lucide-react"
import {
  EntityOrigin,
  EntitySetupLoginType,
  EntityStatus,
  EntityType,
  CryptoWalletConnectionResult,
  AddressSource,
} from "@/types"
import { createCryptoWallet } from "@/services/api"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  useExternalEntityConnection,
  ExternalEntityConnectionModals,
  ENABLE_BANKING_PROVIDER,
} from "@/components/ExternalEntityConnection"
import { isAccountScopedEntity } from "@/utils/entityUtils"
import { getIntegrationName } from "@/lib/integrations"

const INTEGRATION_TABS = ["entities", "providers"] as const

interface CollapsibleEntityCategoryProps {
  contentId: string
  title: string
  icon: ReactNode
  children: ReactNode
  initiallyExpanded?: boolean
}

function CollapsibleEntityCategory({
  contentId,
  title,
  icon,
  children,
  initiallyExpanded = true,
}: CollapsibleEntityCategoryProps) {
  const [isExpanded, setIsExpanded] = useState(initiallyExpanded)

  return (
    <div className="space-y-3">
      <button
        type="button"
        className="flex w-full items-center justify-between text-left text-lg font-medium text-gray-700 transition-colors hover:text-foreground dark:text-gray-300"
        onClick={() => setIsExpanded(prev => !prev)}
        aria-expanded={isExpanded}
        aria-controls={contentId}
      >
        <span className="flex items-center">
          {icon}
          {title}
        </span>
        <ChevronDown
          className={`h-5 w-5 transition-transform ${isExpanded ? "rotate-180" : ""}`}
        />
      </button>
      <AnimatePresence initial={false}>
        {isExpanded && (
          <motion.div
            id={contentId}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: "easeInOut" }}
            className="overflow-hidden"
          >
            {children}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export default function EntityIntegrationsPage() {
  const {
    entities,
    isLoadingEntities,
    fetchEntities,
    showToast,
    externalIntegrations,
  } = useAppContext()
  const {
    isLoggingIn,
    selectedEntity,
    pinRequired,
    challengeRequired,
    inAppConfirmation,
    inAppOldTxsConfirmation,
    cancelInAppConfirmation,
    cancelChallenge,
    selectEntity,
    scrape,
    view,
    setView,
    startExternalLogin,
    disconnectEntity,
    resetState,
  } = useEntityWorkflow()

  const { t } = useI18n()
  const [tab, setTab] = useTabSearchParam(INTEGRATION_TABS, "entities")
  const [hasVisitedProviders, setHasVisitedProviders] = useState(
    tab === "providers",
  )
  const [showAddWallet, setShowAddWallet] = useState(false)
  const [isAddingWallet, setIsAddingWallet] = useState(false)
  const [showManageWallets, setShowManageWallets] = useState(false)
  const [showManageAccounts, setShowManageAccounts] = useState(false)

  useEffect(() => {
    if (tab === "providers") setHasVisitedProviders(true)
  }, [tab])

  const conn = useExternalEntityConnection()
  const {
    hasProviderIntegration,
    hasAvailableEntityProvider,
    linkingExternalEntityId,
    openAddExternalEntity,
    handleContinueExternalEntityLink,
    handleDisconnectExternalProvided,
    handleRelinkExternalProvided,
  } = conn

  const navigate = useNavigate()

  const enableBankingIntegration = externalIntegrations?.find(
    integ => integ.id === ENABLE_BANKING_PROVIDER,
  )
  const enableBankingName = getIntegrationName(
    t,
    ENABLE_BANKING_PROVIDER,
    enableBankingIntegration,
  )
  const goToEnableBankingSetup = () =>
    navigate(`/entities?tab=providers&focus=${ENABLE_BANKING_PROVIDER}`)

  const isCryptoWalletConnected = (entity: any) => {
    return (
      entity.type === EntityType.CRYPTO_WALLET &&
      entity.connected &&
      entity.connected.length > 0
    )
  }

  // Helper function to determine if an entity is connected
  const isEntityConnected = (entity: any) => {
    if (entity.type === EntityType.CRYPTO_WALLET) {
      return isCryptoWalletConnected(entity)
    }
    return (
      entity.status === EntityStatus.CONNECTED ||
      entity.status === EntityStatus.REQUIRES_LOGIN
    )
  }

  // Helper function to determine if an entity is disconnected
  const isEntityDisconnected = (entity: any) => {
    if (entity.type === EntityType.CRYPTO_WALLET) {
      return !isCryptoWalletConnected(entity)
    }
    return entity.status === EntityStatus.DISCONNECTED
  }

  const connectedEntities =
    entities?.filter(
      entity => isEntityConnected(entity) && entity.origin !== "MANUAL",
    ) || []

  const unconnectedEntities =
    entities?.filter(
      entity =>
        isEntityDisconnected(entity) &&
        entity.origin !== "MANUAL" &&
        entity.origin !== EntityOrigin.EXTERNALLY_PROVIDED,
    ) || []

  // Categorize connected entities by type
  const connectedFinancialEntities = connectedEntities.filter(
    entity => entity.type === EntityType.FINANCIAL_INSTITUTION,
  )
  const connectedCryptoEntities = connectedEntities.filter(
    entity => entity.type === EntityType.CRYPTO_WALLET,
  )
  const connectedCryptoExchangeEntities = connectedEntities.filter(
    entity => entity.type === EntityType.CRYPTO_EXCHANGE,
  )
  const connectedMarketForecastEntities = connectedEntities.filter(
    entity => entity.type === EntityType.MARKET_FORECAST_PLATFORM,
  )

  // Categorize unconnected entities by type
  const unconnectedFinancialEntities = unconnectedEntities.filter(
    entity => entity.type === EntityType.FINANCIAL_INSTITUTION,
  )
  const unconnectedCryptoEntities = unconnectedEntities.filter(
    entity => entity.type === EntityType.CRYPTO_WALLET,
  )
  const unconnectedCryptoExchangeEntities = unconnectedEntities.filter(
    entity => entity.type === EntityType.CRYPTO_EXCHANGE,
  )
  const unconnectedMarketForecastEntities = unconnectedEntities.filter(
    entity => entity.type === EntityType.MARKET_FORECAST_PLATFORM,
  )

  const handleEntitySelect = (entity: any) => {
    selectEntity(entity)

    if (entity.type === EntityType.CRYPTO_WALLET) {
      // For crypto wallets, if connected go to features, if not connected show add wallet form
      if (isCryptoWalletConnected(entity)) {
        setView("features")
      } else {
        setShowAddWallet(true)
      }
    } else if (entity.status === EntityStatus.DISCONNECTED) {
      handleLogin(entity)
    } else if (entity.status === EntityStatus.REQUIRES_LOGIN) {
      handleLogin(entity)
    } else {
      setView("features")
    }
  }

  const handleRelogin = (entity: any) => {
    if (
      entity.type === EntityType.FINANCIAL_INSTITUTION ||
      entity.type === EntityType.CRYPTO_EXCHANGE ||
      entity.type === EntityType.MARKET_FORECAST_PLATFORM
    ) {
      selectEntity(entity)
      handleLogin(entity)
    }
  }

  const handleDisconnect = async (entity: any) => {
    if (
      entity.type === EntityType.FINANCIAL_INSTITUTION ||
      entity.type === EntityType.CRYPTO_EXCHANGE ||
      entity.type === EntityType.MARKET_FORECAST_PLATFORM
    ) {
      const accountId = entity.accounts?.[0]?.id
      if (!accountId) return
      await disconnectEntity(entity.id, accountId)
    }
  }

  const handleLogin = (entity: any) => {
    if (entity.setup_login_type === EntitySetupLoginType.MANUAL) {
      setTimeout(() => {
        startExternalLogin(entity)
      }, 100)
    } else {
      setView("login")
    }
  }

  const handleManage = (entity: any) => {
    if (
      entity.type === EntityType.CRYPTO_WALLET &&
      isCryptoWalletConnected(entity)
    ) {
      selectEntity(entity)
      setShowManageWallets(true)
    } else if (isAccountScopedEntity(entity.type)) {
      selectEntity(entity)
      setShowManageAccounts(true)
    }
  }

  const handleAddAccount = (entity: any) => {
    selectEntity(entity)
    setShowManageAccounts(false)
    handleLogin(entity)
  }

  const handleAddWallet = async (
    data: AddWalletSubmitData,
  ): Promise<CryptoWalletConnectionResult | void> => {
    if (!selectedEntity) return

    setIsAddingWallet(true)
    try {
      const result = await createCryptoWallet({
        entityId: selectedEntity.id,
        name: data.name,
        addresses: data.addresses.map(a => a.trim()),
        source: data.source,
        xpub: data.xpub,
        script_type: data.scriptType,
        includeWalletTokens: data.includeWalletTokens,
      })

      if (data.source === AddressSource.DERIVED) {
        const failedEntries = result?.failed ?? {}
        const failedCount = Object.keys(failedEntries).length

        if (failedCount > 0) {
          return result
        }

        await scrape(selectedEntity, selectedEntity.features)
        await fetchEntities()
        showToast(t.walletForm.toasts.allSuccess, "success")
        setShowAddWallet(false)
        setView("entities")
        return result
      }

      const normalizedAddresses = data.addresses.map(a => a.trim())
      const failedEntries = result?.failed ?? {}
      const failedCount = Object.keys(failedEntries).length
      const successCount = normalizedAddresses.length - failedCount

      if (successCount > 0) {
        await scrape(selectedEntity, selectedEntity.features)
        await fetchEntities()

        const toastMessage =
          successCount === normalizedAddresses.length
            ? t.walletForm.toasts.allSuccess
            : successCount === 1
              ? t.walletForm.toasts.partialSuccessSingle
              : t.walletForm.toasts.partialSuccessMultiple.replace(
                  "{count}",
                  successCount.toString(),
                )

        showToast(toastMessage, "success")
      }

      if (failedCount === 0) {
        setShowAddWallet(false)
        setView("entities")
      } else if (successCount === 0) {
        showToast(t.walletForm.toasts.allFailed, "error")
      }

      return result
    } finally {
      setIsAddingWallet(false)
    }
  }

  const handleCancelAddWallet = () => {
    setShowAddWallet(false)
    setView("entities")
  }

  const handleBackFromManageWallets = () => {
    setShowManageWallets(false)
    setView("entities")
  }

  const handleAddWalletFromManage = () => {
    setShowManageWallets(false)
    setShowAddWallet(true)
  }

  const closeEntityView = () => {
    if (!isLoggingIn) resetState()
    setView("entities")
  }

  useModalBackHandler(showManageWallets, handleBackFromManageWallets)
  useModalBackHandler(view === "login" && !pinRequired, closeEntityView)
  useModalBackHandler(view === "features" && !pinRequired, closeEntityView)
  useModalBackHandler(view === "external-login", () => setView("entities"))
  useModalBackHandler(inAppConfirmation, cancelInAppConfirmation)
  useModalBackHandler(challengeRequired, cancelChallenge)
  useModalBackLock(pinRequired && isLoggingIn)

  // Scroll to enabled crypto wallets section when URL hash is present
  const { hash } = useLocation()
  const hasScrolledToCrypto = useRef(false)
  useEffect(() => {
    if (
      tab === "entities" &&
      hash === "#crypto-enabled" &&
      !hasScrolledToCrypto.current
    ) {
      setTimeout(() => {
        const el = document.getElementById("crypto-enabled")
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "start" })
          hasScrolledToCrypto.current = true
        }
      }, 80)
    }
  }, [hash, connectedCryptoEntities.length, view, tab])

  return (
    <>
      <motion.div
        className="space-y-6 select-none"
        variants={fadeListContainer}
        initial="hidden"
        animate="show"
      >
        <motion.div
          className="flex justify-between items-center"
          variants={fadeListItem}
        >
          <h1 className="text-3xl font-bold">{t.entities.title}</h1>
        </motion.div>

        <PageTabs
          tabs={[
            { key: "entities", label: t.entities.tabEntities, Icon: Landmark },
            { key: "providers", label: t.entities.tabProviders, Icon: Blocks },
          ]}
          active={tab}
          onChange={setTab}
          layoutId="integration-tabs"
        />

        {!__CONNECTIONS__ && tab === "entities" && (
          <motion.div variants={fadeListItem}>
            <p className="text-sm text-muted-foreground">
              {t.entities.storeNotice.split("{link}")[0]}
              <a
                href="https://finanze.me"
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary underline"
              >
                {t.entities.storeNoticeLink}
              </a>
              {t.entities.storeNotice.split("{link}")[1]}
            </p>
          </motion.div>
        )}

        <motion.div
          variants={fadeListItem}
          role="tabpanel"
          aria-label={t.entities.tabEntities}
          hidden={tab !== "entities"}
        >
          <AnimatePresence mode="wait">
            {isLoadingEntities ? (
              <motion.div
                key="loading"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="flex flex-col justify-center items-center h-64"
              >
                <LoadingSpinner size="lg" />
                <p className="mt-4 text-gray-500 dark:text-gray-400">
                  {t.common.loading}
                </p>
              </motion.div>
            ) : (
              <motion.div
                key="entities"
                variants={fadeListContainer}
                initial="hidden"
                animate="show"
                className="space-y-8"
              >
                {connectedEntities.length > 0 && (
                  <motion.div variants={fadeListItem} className="space-y-6">
                    {/* Financial Institutions */}
                    {connectedFinancialEntities.length > 0 && (
                      <CollapsibleEntityCategory
                        contentId="connected-financial-institutions"
                        title={t.entities.financialInstitutions}
                        icon={<Landmark className="mr-2 h-5 w-5" />}
                      >
                        <motion.div
                          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"
                          variants={fadeListContainer}
                          initial={false}
                          animate="show"
                        >
                          {connectedFinancialEntities.map(entity => (
                            <motion.div key={entity.id} variants={fadeListItem}>
                              <EntityCard
                                entity={entity}
                                onSelect={() => handleEntitySelect(entity)}
                                onRelogin={() => handleRelogin(entity)}
                                onDisconnect={() => handleDisconnect(entity)}
                                onManage={() => handleManage(entity)}
                                onAddAccount={() => handleAddAccount(entity)}
                                onExternalContinue={
                                  handleContinueExternalEntityLink
                                }
                                onExternalDisconnect={
                                  handleDisconnectExternalProvided
                                }
                                linkingExternalEntityId={
                                  linkingExternalEntityId
                                }
                                onExternalRelink={handleRelinkExternalProvided}
                              />
                            </motion.div>
                          ))}
                        </motion.div>
                      </CollapsibleEntityCategory>
                    )}

                    {/* Crypto Wallets */}
                    {connectedCryptoEntities.length > 0 && (
                      <CollapsibleEntityCategory
                        contentId="crypto-enabled"
                        title={t.entities.cryptoWallets}
                        icon={<Wallet className="mr-2 h-5 w-5" />}
                      >
                        <motion.div
                          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"
                          variants={fadeListContainer}
                          initial={false}
                          animate="show"
                        >
                          {connectedCryptoEntities.map(entity => (
                            <motion.div key={entity.id} variants={fadeListItem}>
                              <EntityCard
                                entity={entity}
                                onSelect={() => handleEntitySelect(entity)}
                                onRelogin={() => handleRelogin(entity)}
                                onDisconnect={() => handleDisconnect(entity)}
                                onManage={() => handleManage(entity)}
                                onAddAccount={() => handleAddAccount(entity)}
                                onExternalContinue={
                                  handleContinueExternalEntityLink
                                }
                                onExternalDisconnect={
                                  handleDisconnectExternalProvided
                                }
                                linkingExternalEntityId={
                                  linkingExternalEntityId
                                }
                              />
                            </motion.div>
                          ))}
                        </motion.div>
                      </CollapsibleEntityCategory>
                    )}

                    {/* Crypto Exchanges */}
                    {connectedCryptoExchangeEntities.length > 0 && (
                      <CollapsibleEntityCategory
                        contentId="connected-crypto-exchanges"
                        title={t.entities.cryptoExchanges}
                        icon={<Bitcoin className="mr-2 h-5 w-5" />}
                      >
                        <motion.div
                          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"
                          variants={fadeListContainer}
                          initial={false}
                          animate="show"
                        >
                          {connectedCryptoExchangeEntities.map(entity => (
                            <motion.div key={entity.id} variants={fadeListItem}>
                              <EntityCard
                                entity={entity}
                                onSelect={() => handleEntitySelect(entity)}
                                onRelogin={() => handleRelogin(entity)}
                                onDisconnect={() => handleDisconnect(entity)}
                                onManage={() => handleManage(entity)}
                                onAddAccount={() => handleAddAccount(entity)}
                                onExternalContinue={
                                  handleContinueExternalEntityLink
                                }
                                onExternalDisconnect={
                                  handleDisconnectExternalProvided
                                }
                                linkingExternalEntityId={
                                  linkingExternalEntityId
                                }
                              />
                            </motion.div>
                          ))}
                        </motion.div>
                      </CollapsibleEntityCategory>
                    )}

                    {/* Other */}
                    {connectedMarketForecastEntities.length > 0 && (
                      <CollapsibleEntityCategory
                        contentId="connected-other"
                        title={t.management.other}
                        icon={<MoreHorizontal className="mr-2 h-5 w-5" />}
                      >
                        <motion.div
                          className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3"
                          variants={fadeListContainer}
                          initial={false}
                          animate="show"
                        >
                          {connectedMarketForecastEntities.map(entity => (
                            <motion.div key={entity.id} variants={fadeListItem}>
                              <EntityCard
                                entity={entity}
                                onSelect={() => handleEntitySelect(entity)}
                                onRelogin={() => handleRelogin(entity)}
                                onDisconnect={() => handleDisconnect(entity)}
                                onManage={() => handleManage(entity)}
                                onAddAccount={() => handleAddAccount(entity)}
                                onExternalContinue={
                                  handleContinueExternalEntityLink
                                }
                                onExternalDisconnect={
                                  handleDisconnectExternalProvided
                                }
                                linkingExternalEntityId={
                                  linkingExternalEntityId
                                }
                              />
                            </motion.div>
                          ))}
                        </motion.div>
                      </CollapsibleEntityCategory>
                    )}
                  </motion.div>
                )}

                <motion.div variants={fadeListItem} className="space-y-6">
                  <h2 className="text-xl font-semibold">
                    {t.entities.available}
                  </h2>

                  {/* Financial Institutions */}
                  <div className="space-y-3">
                    <CollapsibleEntityCategory
                      contentId="available-financial-institutions"
                      title={t.entities.financialInstitutions}
                      icon={<Landmark className="mr-2 h-5 w-5" />}
                    >
                      <motion.div
                        className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"
                        variants={fadeListContainer}
                      >
                        {/* Add External Entity Card */}
                        {hasAvailableEntityProvider && (
                          <motion.div variants={fadeListItem}>
                            <Card
                              className="transition-all border-l-4 border-l-gray-300 opacity-100 cursor-pointer hover:shadow-lg hover:shadow-md"
                              onClick={() => {
                                if (hasProviderIntegration) {
                                  openAddExternalEntity()
                                } else {
                                  goToEnableBankingSetup()
                                }
                              }}
                            >
                              <CardHeader className="pb-0 p-4">
                                <CardTitle className="flex items-center justify-between gap-2 flex-wrap">
                                  <div className="flex items-center min-w-0 max-sm:w-full max-sm:justify-center">
                                    <div className="w-12 h-12 mr-3 flex-shrink-0 relative select-none">
                                      <div className="absolute inset-0">
                                        <img
                                          src="icons/santander.png"
                                          alt=""
                                          className="absolute top-0 left-1/2 -translate-x-1/2 w-6 h-6 object-contain rounded pointer-events-none select-none"
                                          style={{
                                            transform:
                                              "translate(-50%,-10%) rotate(-10deg)",
                                          }}
                                          draggable={false}
                                        />
                                        <img
                                          src="icons/sabadell.png"
                                          alt=""
                                          className="absolute left-0 top-1/2 -translate-y-1/2 w-6 h-6 object-contain rounded pointer-events-none select-none"
                                          style={{
                                            transform:
                                              "translate(0,-45%) rotate(6deg)",
                                          }}
                                          draggable={false}
                                        />
                                        <img
                                          src="icons/n26.png"
                                          alt=""
                                          className="absolute bottom-0 left-1/2 -translate-x-1/2 w-6 h-6 object-contain rounded pointer-events-none select-none"
                                          style={{
                                            transform:
                                              "translate(-55%,10%) rotate(9deg)",
                                          }}
                                          draggable={false}
                                        />
                                        <img
                                          src="icons/vivid.png"
                                          alt=""
                                          className="absolute right-0 top-1/2 -translate-y-1/2 w-6 h-6 object-contain rounded pointer-events-none select-none"
                                          style={{
                                            transform:
                                              "translate(0%,-45%) rotate(-7deg)",
                                          }}
                                          draggable={false}
                                        />
                                      </div>
                                    </div>
                                    <span className="truncate">
                                      {t.entities.moreFinancialInstitutionsCard}
                                    </span>
                                  </div>
                                  {!hasProviderIntegration && (
                                    <div className="flex items-center gap-2 flex-shrink-0 max-sm:w-full max-sm:justify-center max-sm:flex-wrap">
                                      <Popover>
                                        <PopoverTrigger asChild>
                                          <Badge
                                            variant="outline"
                                            className="hover:bg-red-100 hover:text-red-700 dark:hover:bg-red-900/20 dark:hover:text-red-300 cursor-pointer transition-colors"
                                            onClick={e => e.stopPropagation()}
                                          >
                                            {
                                              t.entities
                                                .requiresProviderIntegration
                                            }
                                          </Badge>
                                        </PopoverTrigger>
                                        <PopoverContent
                                          className="w-80"
                                          onClick={e => e.stopPropagation()}
                                        >
                                          <div className="space-y-2">
                                            <div className="flex items-center gap-2">
                                              <AlertCircle className="h-9 w-9 text-red-500" />
                                              <h4 className="font-medium text-sm">
                                                {
                                                  t.entities
                                                    .setupIntegrationsMessage
                                                }
                                              </h4>
                                            </div>
                                            <div className="space-y-1">
                                              <div className="text-sm ml-8">
                                                • {enableBankingName}
                                              </div>
                                            </div>
                                            <Button
                                              size="sm"
                                              className="w-full mt-8"
                                              onClick={goToEnableBankingSetup}
                                            >
                                              <Settings className="mr-2 h-3 w-3" />
                                              {t.entities.goToProviders}
                                            </Button>
                                          </div>
                                        </PopoverContent>
                                      </Popover>
                                    </div>
                                  )}
                                </CardTitle>
                              </CardHeader>
                            </Card>
                          </motion.div>
                        )}
                        {unconnectedFinancialEntities.map(entity => (
                          <motion.div key={entity.id} variants={fadeListItem}>
                            <EntityCard
                              entity={entity}
                              onSelect={() => handleEntitySelect(entity)}
                              onRelogin={() => handleRelogin(entity)}
                              onDisconnect={() => handleDisconnect(entity)}
                              onManage={() => handleManage(entity)}
                              onAddAccount={() => handleAddAccount(entity)}
                              onExternalContinue={
                                handleContinueExternalEntityLink
                              }
                              onExternalDisconnect={
                                handleDisconnectExternalProvided
                              }
                              linkingExternalEntityId={linkingExternalEntityId}
                              onExternalRelink={handleRelinkExternalProvided}
                            />
                          </motion.div>
                        ))}
                      </motion.div>
                    </CollapsibleEntityCategory>
                  </div>

                  {/* Crypto Wallets */}
                  {unconnectedCryptoEntities.length > 0 && (
                    <CollapsibleEntityCategory
                      contentId="available-crypto-wallets"
                      title={t.entities.cryptoWallets}
                      icon={<Wallet className="mr-2 h-5 w-5" />}
                    >
                      <motion.div
                        className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"
                        variants={fadeListContainer}
                      >
                        {unconnectedCryptoEntities.map(entity => (
                          <motion.div key={entity.id} variants={fadeListItem}>
                            <EntityCard
                              entity={entity}
                              onSelect={() => handleEntitySelect(entity)}
                              onRelogin={() => handleRelogin(entity)}
                              onDisconnect={() => handleDisconnect(entity)}
                              onManage={() => handleManage(entity)}
                              onAddAccount={() => handleAddAccount(entity)}
                              onExternalContinue={
                                handleContinueExternalEntityLink
                              }
                              onExternalDisconnect={
                                handleDisconnectExternalProvided
                              }
                              linkingExternalEntityId={linkingExternalEntityId}
                              onExternalRelink={handleRelinkExternalProvided}
                            />
                          </motion.div>
                        ))}
                      </motion.div>
                    </CollapsibleEntityCategory>
                  )}

                  {/* Crypto Exchanges */}
                  {unconnectedCryptoExchangeEntities.length > 0 && (
                    <CollapsibleEntityCategory
                      contentId="available-crypto-exchanges"
                      title={t.entities.cryptoExchanges}
                      icon={<Bitcoin className="mr-2 h-5 w-5" />}
                    >
                      <motion.div
                        className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"
                        variants={fadeListContainer}
                      >
                        {unconnectedCryptoExchangeEntities.map(entity => (
                          <motion.div key={entity.id} variants={fadeListItem}>
                            <EntityCard
                              entity={entity}
                              onSelect={() => handleEntitySelect(entity)}
                              onRelogin={() => handleRelogin(entity)}
                              onDisconnect={() => handleDisconnect(entity)}
                              onManage={() => handleManage(entity)}
                              onAddAccount={() => handleAddAccount(entity)}
                              onExternalContinue={
                                handleContinueExternalEntityLink
                              }
                              onExternalDisconnect={
                                handleDisconnectExternalProvided
                              }
                              linkingExternalEntityId={linkingExternalEntityId}
                              onExternalRelink={handleRelinkExternalProvided}
                            />
                          </motion.div>
                        ))}
                      </motion.div>
                    </CollapsibleEntityCategory>
                  )}

                  {/* Other */}
                  {unconnectedMarketForecastEntities.length > 0 && (
                    <CollapsibleEntityCategory
                      contentId="available-other"
                      title={t.management.other}
                      icon={<MoreHorizontal className="mr-2 h-5 w-5" />}
                      initiallyExpanded={false}
                    >
                      <motion.div
                        className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3"
                        variants={fadeListContainer}
                      >
                        {unconnectedMarketForecastEntities.map(entity => (
                          <motion.div key={entity.id} variants={fadeListItem}>
                            <EntityCard
                              entity={entity}
                              onSelect={() => handleEntitySelect(entity)}
                              onRelogin={() => handleRelogin(entity)}
                              onDisconnect={() => handleDisconnect(entity)}
                              onManage={() => handleManage(entity)}
                              onAddAccount={() => handleAddAccount(entity)}
                              onExternalContinue={
                                handleContinueExternalEntityLink
                              }
                              onExternalDisconnect={
                                handleDisconnectExternalProvided
                              }
                              linkingExternalEntityId={linkingExternalEntityId}
                              onExternalRelink={handleRelinkExternalProvided}
                            />
                          </motion.div>
                        ))}
                      </motion.div>
                    </CollapsibleEntityCategory>
                  )}
                </motion.div>
              </motion.div>
            )}
          </AnimatePresence>
        </motion.div>
        <div
          role="tabpanel"
          aria-label={t.entities.tabProviders}
          hidden={tab !== "providers"}
        >
          {(tab === "providers" || hasVisitedProviders) && <ProvidersTab />}
        </div>
      </motion.div>

      {/* Login Modal */}
      <AnimatePresence>
        {view === "login" && selectedEntity && !pinRequired && (
          <motion.div
            key="login-modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 px-4 py-8"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative w-full max-w-md mx-auto"
            >
              {isLoggingIn ? (
                <div className="flex flex-col justify-center items-center h-64 rounded-lg border border-border bg-background px-6">
                  <LoadingSpinner size="lg" />
                  <p className="mt-4 text-gray-500 dark:text-gray-400">
                    {t.common.loading}
                  </p>
                </div>
              ) : (
                <LoginForm />
              )}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* External Login Modal */}
      <AnimatePresence>
        {view === "external-login" && selectedEntity && (
          <motion.div
            key="external-login-modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 px-4 py-8"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative w-full max-w-md mx-auto"
            >
              <Card className="w-full">
                <CardHeader>
                  <CardTitle className="text-center flex items-center justify-center">
                    <ExternalLink className="mr-2 h-5 w-5" />
                    {t.login.externalLogin} {selectedEntity.name}
                  </CardTitle>
                  <button
                    onClick={() => setView("entities")}
                    className="absolute top-3 right-3 p-1 rounded-full hover:bg-muted transition-colors"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </CardHeader>
                <CardContent className="text-center">
                  <div className="flex flex-col items-center justify-center py-8">
                    <LoadingSpinner size="lg" className="mb-4" />
                    <p>{t.login.externalLoginInProgress}</p>
                  </div>
                </CardContent>
              </Card>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Feature Selector Modal */}
      <AnimatePresence>
        {view === "features" && selectedEntity && !pinRequired && (
          <motion.div
            key="features-modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 px-4 py-8"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative w-full max-w-md mx-auto"
            >
              <FeatureSelector />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* In-App Confirmation Modal */}
      <AnimatePresence>
        {inAppConfirmation && selectedEntity && (
          <motion.div
            key="in-app-modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 px-4 py-8"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative w-full max-w-md mx-auto"
            >
              <Card className="w-full">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <Smartphone className="h-5 w-5" />
                    {t.login.inAppConfirmationTitle} {selectedEntity.name}
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col items-center py-8">
                  <LoadingSpinner size="lg" />
                  <p className="mt-4 text-center text-muted-foreground">
                    {inAppOldTxsConfirmation
                      ? t.login.inAppOldTxsConfirmationMessage
                      : t.login.inAppConfirmationMessage}
                  </p>
                  <Button
                    variant="outline"
                    className="mt-6"
                    onClick={cancelInAppConfirmation}
                  >
                    {t.common.cancel}
                  </Button>
                </CardContent>
              </Card>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* PIN Modal */}
      <AnimatePresence>
        {pinRequired && selectedEntity && (
          <motion.div
            key="pin-modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 px-4 py-8"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative w-full max-w-md mx-auto"
            >
              {isLoggingIn ? (
                <div className="flex flex-col justify-center items-center h-64 rounded-lg border border-border bg-background px-6">
                  <LoadingSpinner size="lg" />
                  <p className="mt-4 text-gray-500 dark:text-gray-400">
                    {t.common.loading}
                  </p>
                </div>
              ) : (
                <PinPad />
              )}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {challengeRequired && selectedEntity && (
          <motion.div
            key="challenge-modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 px-4 py-8"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative w-full max-w-md mx-auto"
            >
              <Card className="w-full">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <ShieldCheck className="h-5 w-5" />
                    {t.login.challengeTitle} {selectedEntity.name}
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col items-center py-8">
                  <LoadingSpinner size="lg" />
                  <p className="mt-4 text-center text-muted-foreground">
                    {t.login.challengeMessage}
                  </p>
                  <Button
                    variant="outline"
                    className="mt-6"
                    onClick={cancelChallenge}
                  >
                    {t.common.cancel}
                  </Button>
                </CardContent>
              </Card>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Add Wallet Modal */}
      <AnimatePresence>
        {showAddWallet && selectedEntity && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[70] p-2 md:p-4"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="w-full max-w-md md:max-w-6xl max-h-[92vh]"
            >
              <AddWalletForm
                entity={selectedEntity}
                onSubmit={handleAddWallet}
                onCancel={handleCancelAddWallet}
                isLoading={isAddingWallet}
              />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Manage Wallets Modal */}
      <AnimatePresence>
        {showManageWallets && selectedEntity && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[70] p-4"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="bg-background rounded-lg shadow-2xl border w-full max-w-6xl max-h-[90vh] flex flex-col overflow-hidden"
            >
              <div className="flex-1 overflow-y-auto p-3 sm:p-6 min-h-0">
                <ManageWalletsView
                  entityId={selectedEntity.id}
                  onBack={handleBackFromManageWallets}
                  onAddWallet={handleAddWalletFromManage}
                  onWalletUpdated={fetchEntities}
                  onClose={handleBackFromManageWallets}
                />
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Manage Accounts Dialog for account-scoped entities */}
      {selectedEntity && (
        <ManageAccountsDialog
          entity={selectedEntity}
          isOpen={showManageAccounts}
          onClose={() => setShowManageAccounts(false)}
          onAddAccount={() => handleAddAccount(selectedEntity)}
        />
      )}

      <ExternalEntityConnectionModals conn={conn} />
    </>
  )
}
