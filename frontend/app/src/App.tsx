import { Routes, Route, Navigate, useSearchParams } from "react-router-dom"
import { Layout } from "@/components/layout/Layout"
import EntityIntegrationsPage from "./pages/EntityIntegrationsPage"
import DashboardPage from "./pages/DashboardPage"
import SettingsPage from "./pages/SettingsPage"
import ExportPage from "./pages/ExportPage"
import TransactionsPage from "./pages/TransactionsPage"
import StocksInvestmentPage from "./pages/StocksInvestmentPage"
import FundsInvestmentPage from "./pages/FundsInvestmentPage"
import DepositsInvestmentPage from "./pages/DepositsInvestmentPage"
import FactoringInvestmentPage from "./pages/FactoringInvestmentPage"
import RealEstateCFInvestmentPage from "./pages/RealEstateCFInvestmentPage"
import AlternativesInvestmentPage from "./pages/AlternativesInvestmentPage"
import CryptoInvestmentPage from "./pages/CryptoInvestmentPage"
import CommoditiesInvestmentPage from "./pages/CommoditiesInvestmentPage"
import MarketForecastInvestmentPage from "./pages/MarketForecastInvestmentPage"
import InvestmentsPage from "./pages/InvestmentsPage"
import BankingPage from "./pages/BankingPage"
import RealEstatePage from "./pages/RealEstatePage"
import RealEstateDetailsPage from "./pages/RealEstateDetailsPage"
import LoginPage from "./pages/LoginPage"
import RecurringMoneyPage from "./pages/RecurringMoneyPage"
import PendingMoneyPage from "./pages/PendingMoneyPage"
import ManagementPage from "./pages/ManagementPage"
import CashflowPage from "./pages/CashflowPage"
import CalculationsPage from "./pages/CalculationsPage"
import { useAuth } from "./context/AuthContext"
import SplashScreen from "./components/SplashScreen"
import { RestrictedRegionScreen } from "./components/auth/RestrictedRegionScreen"
import { useRegionRestriction } from "./hooks/useRegionRestriction"
import { FinancialDataProvider } from "./context/FinancialDataContext"
import { LabelsProvider } from "./context/LabelsContext"
import { GoalsProvider } from "./context/GoalsContext"
import { InstrumentExposureProvider } from "./context/InstrumentExposureContext"
import { ExposureSuggestionsProvider } from "./context/ExposureSuggestionsContext"
import { CalculationsProvider } from "./context/CalculationsContext"
import { PinnedShortcutsProvider } from "./context/PinnedShortcutsContext"
import { BottomNavProvider } from "./context/BottomNavContext"
import { ReleaseUpdateModal } from "./components/ReleaseUpdateModal"
import { MobileReleaseUpdateModal } from "./components/MobileReleaseUpdateModal"
import { GlobalEntityModals } from "./components/GlobalEntityModals"
import { useReleaseUpdate } from "./hooks/useReleaseUpdate"
import { EntityWorkflowProvider } from "./context/EntityWorkflowContext"
import { FileImportJobProvider } from "./context/FileImportJobContext"
import { BackupAlertSync } from "./components/BackupAlertSync"
import { useState, useEffect, useRef } from "react"
import { useAutoUpdater } from "./hooks/useAutoUpdater"
import { useAndroidApkUpdater } from "./hooks/useAndroidApkUpdater"
import { getPlatformAssets } from "@/utils/releaseUtils"
import { isStableVersion } from "@/utils/buildVersion"
import { isNativeMobile, isAndroid } from "@/lib/platform"
import { PlatformType } from "@/types"

function LegacyLabelsRedirect() {
  const [searchParams] = useSearchParams()
  const tab = searchParams.get("tab")
  const target = tab === "rules" || tab === "automation" ? tab : "labels"
  return <Navigate to={`/management/cashflow?tab=${target}`} replace />
}

function App() {
  const { isAuthenticated, isInitializing } = useAuth()
  const regionRestricted = useRegionRestriction()
  const [showReleaseModal, setShowReleaseModal] = useState(false)
  const releaseModalDismissedRef = useRef(false)
  const [skippedVersions, setSkippedVersions] = useState<string[]>([])
  const androidUpdateEnabled = isAndroid() && __CONNECTIONS__
  const nativeAutoUpdateEnabled = isStableVersion(__APP_VERSION__)
  const {
    state: apkUpdaterState,
    download: downloadApk,
    install: installApk,
  } = useAndroidApkUpdater()
  const {
    state: autoUpdateState,
    downloadUpdate: startAutoUpdateDownload,
    quitAndInstall: startAutoUpdateInstallation,
  } = useAutoUpdater({
    checkOnMount:
      nativeAutoUpdateEnabled &&
      isAuthenticated &&
      !isInitializing &&
      !isNativeMobile(),
  })

  // Load skipped versions from localStorage on mount
  useEffect(() => {
    try {
      const stored = localStorage.getItem("finanze-skipped-versions")
      if (stored) {
        setSkippedVersions(JSON.parse(stored))
      }
    } catch (error) {
      console.error("Error loading skipped versions:", error)
    }
  }, [])

  // Save skipped versions to localStorage whenever they change
  useEffect(() => {
    try {
      localStorage.setItem(
        "finanze-skipped-versions",
        JSON.stringify(skippedVersions),
      )
    } catch (error) {
      console.error("Error saving skipped versions:", error)
    }
  }, [skippedVersions])

  const { updateInfo } = useReleaseUpdate({
    checkOnMount:
      isAuthenticated &&
      !isInitializing &&
      (!isNativeMobile() || androidUpdateEnabled),
    skipVersions: skippedVersions,
    onUpdateAvailable: () => {
      if (isAuthenticated && !releaseModalDismissedRef.current) {
        setShowReleaseModal(true)
      }
    },
  })

  const handleCloseReleaseModal = () => {
    releaseModalDismissedRef.current = true
    setShowReleaseModal(false)
  }

  const handleSkipVersion = (version: string) => {
    releaseModalDismissedRef.current = true
    setSkippedVersions(prev => [...prev, version])
    setShowReleaseModal(false)
  }

  useEffect(() => {
    if (
      isAuthenticated &&
      !isNativeMobile() &&
      autoUpdateState.isSupported &&
      autoUpdateState.updateInfo &&
      !releaseModalDismissedRef.current
    ) {
      setShowReleaseModal(true)
    }
  }, [autoUpdateState.isSupported, autoUpdateState.updateInfo, isAuthenticated])

  if (isInitializing) {
    return <SplashScreen />
  }

  if (!isAuthenticated) {
    if (regionRestricted === null) {
      return <SplashScreen />
    }
    if (regionRestricted) {
      return <RestrictedRegionScreen />
    }
    return (
      <>
        <LoginPage />
        <Routes>
          <Route path="/login" element={null} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </>
    )
  }

  return (
    <EntityWorkflowProvider>
      <FinancialDataProvider>
        <LabelsProvider>
          <GoalsProvider>
            <PinnedShortcutsProvider>
              <BottomNavProvider>
                <FileImportJobProvider>
                  <BackupAlertSync />
                  <CalculationsProvider>
                    <InstrumentExposureProvider>
                      <ExposureSuggestionsProvider>
                        <Layout>
                          <Routes>
                            <Route path="/" element={<DashboardPage />} />
                            <Route path="/banking" element={<BankingPage />} />
                            <Route
                              path="/real-estate"
                              element={<RealEstatePage />}
                            />
                            <Route
                              path="/real-estate/:id"
                              element={<RealEstateDetailsPage />}
                            />
                            <Route
                              path="/entities"
                              element={<EntityIntegrationsPage />}
                            />
                            <Route
                              path="/transactions"
                              element={<TransactionsPage />}
                            />
                            <Route
                              path="/investments"
                              element={<InvestmentsPage />}
                            />
                            <Route
                              path="/investments/stocks-etfs"
                              element={<StocksInvestmentPage />}
                            />
                            <Route
                              path="/investments/funds"
                              element={<FundsInvestmentPage />}
                            />
                            <Route
                              path="/investments/deposits"
                              element={<DepositsInvestmentPage />}
                            />
                            <Route
                              path="/investments/factoring"
                              element={<FactoringInvestmentPage />}
                            />
                            <Route
                              path="/investments/real-estate-cf"
                              element={<RealEstateCFInvestmentPage />}
                            />
                            <Route
                              path="/investments/alternatives"
                              element={<AlternativesInvestmentPage />}
                            />
                            <Route
                              path="/investments/crypto"
                              element={<CryptoInvestmentPage />}
                            />
                            <Route
                              path="/investments/market-forecast"
                              element={<MarketForecastInvestmentPage />}
                            />
                            <Route
                              path="/investments/commodities"
                              element={<CommoditiesInvestmentPage />}
                            />
                            <Route
                              path="/management"
                              element={<ManagementPage />}
                            />
                            <Route
                              path="/management/recurring"
                              element={<RecurringMoneyPage />}
                            />
                            <Route
                              path="/management/pending"
                              element={<PendingMoneyPage />}
                            />
                            <Route
                              path="/management/auto-contributions"
                              element={
                                <Navigate
                                  to="/management/recurring?tab=investments"
                                  replace
                                />
                              }
                            />
                            <Route
                              path="/management/labels"
                              element={<LegacyLabelsRedirect />}
                            />
                            <Route
                              path="/management/cashflow"
                              element={<CashflowPage />}
                            />
                            <Route
                              path="/calculations"
                              element={<CalculationsPage />}
                            />
                            <Route path="/export" element={<ExportPage />} />
                            <Route
                              path="/settings"
                              element={<SettingsPage />}
                            />
                            <Route
                              path="*"
                              element={<Navigate to="/" replace />}
                            />
                          </Routes>
                        </Layout>
                      </ExposureSuggestionsProvider>
                    </InstrumentExposureProvider>
                  </CalculationsProvider>

                  {/* Release Update Modal */}
                  {!isNativeMobile() &&
                    showReleaseModal &&
                    updateInfo?.hasUpdate &&
                    updateInfo.release && (
                      <ReleaseUpdateModal
                        isOpen={showReleaseModal}
                        onClose={handleCloseReleaseModal}
                        currentVersion={updateInfo.currentVersion}
                        latestVersion={updateInfo.latestVersion}
                        release={updateInfo.release}
                        onSkipVersion={handleSkipVersion}
                        autoUpdateSupported={
                          nativeAutoUpdateEnabled && autoUpdateState.isSupported
                        }
                        isAutoUpdateDownloading={autoUpdateState.isDownloading}
                        autoUpdateProgress={autoUpdateState.progress}
                        autoUpdateDownloadedBytes={
                          autoUpdateState.downloadedBytes
                        }
                        autoUpdateTotalBytes={autoUpdateState.totalBytes}
                        isAutoUpdateDownloaded={autoUpdateState.isDownloaded}
                        autoUpdateErrorMessage={
                          autoUpdateState.error?.message ?? null
                        }
                        onStartAutoUpdate={() => {
                          void startAutoUpdateDownload()
                        }}
                        onInstallAutoUpdate={() => {
                          void startAutoUpdateInstallation()
                        }}
                      />
                    )}

                  {/* Android APK Update Modal */}
                  {androidUpdateEnabled &&
                    showReleaseModal &&
                    updateInfo?.hasUpdate &&
                    updateInfo.release &&
                    (() => {
                      const apkAsset = getPlatformAssets(
                        updateInfo.release,
                        PlatformType.ANDROID,
                      )[0]
                      if (!apkAsset) return null
                      return (
                        <MobileReleaseUpdateModal
                          isOpen={showReleaseModal}
                          onClose={handleCloseReleaseModal}
                          currentVersion={updateInfo.currentVersion}
                          latestVersion={updateInfo.latestVersion}
                          release={updateInfo.release}
                          onSkipVersion={handleSkipVersion}
                          isDownloading={apkUpdaterState.isDownloading}
                          isDownloaded={apkUpdaterState.isDownloaded}
                          needsPermission={apkUpdaterState.needsPermission}
                          progress={apkUpdaterState.progress}
                          downloadedBytes={apkUpdaterState.downloadedBytes}
                          totalBytes={apkUpdaterState.totalBytes}
                          errorMessage={apkUpdaterState.error}
                          onDownload={() => {
                            void downloadApk(
                              apkAsset.url,
                              apkAsset.name,
                              apkAsset.size,
                            )
                          }}
                          onInstall={() => {
                            void installApk()
                          }}
                        />
                      )
                    })()}

                  <GlobalEntityModals />
                </FileImportJobProvider>
              </BottomNavProvider>
            </PinnedShortcutsProvider>
          </GoalsProvider>
        </LabelsProvider>
      </FinancialDataProvider>
    </EntityWorkflowProvider>
  )
}

export default App
