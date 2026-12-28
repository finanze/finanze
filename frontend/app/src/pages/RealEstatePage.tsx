import { useState, useEffect } from "react"
import { motion } from "framer-motion"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { useNavigate } from "react-router-dom"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import { Button } from "@/components/ui/Button"
import { Card } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import { DeletePropertyDialog } from "@/components/ui/DeletePropertyDialog"
import {
  Plus,
  Edit,
  Trash2,
  Home,
  MapPin,
  Calendar,
  Bed,
  Bath,
  ArrowLeft,
} from "lucide-react"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { Sensitive } from "@/components/ui/Sensitive"
import { RealEstate, DeleteRealEstateRequest } from "@/types"
import { deleteRealEstate, getImageUrl } from "@/services/api"
import { RealEstateFormModal } from "@/components/RealEstateFormModal"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { RentalCashflow } from "@/components/real-estate/RentalCashflow"
import { VacancyToggle } from "@/components/real-estate/VacancyToggle"

const formatEstimatedMarketValue = (
  value: number,
  locale: string,
  currency: string,
) =>
  formatCurrency(value, locale, currency, undefined, {
    minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
  })

export default function RealEstatePage() {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const { refreshFlows, realEstateList, refreshRealEstate } = useFinancialData()
  const navigate = useNavigate()

  const [loadingRE, setLoadingRE] = useState(true)
  const [isFormModalOpen, setIsFormModalOpen] = useState(false)
  const [editingProperty, setEditingProperty] = useState<RealEstate | null>(
    null,
  )
  const [isDeleteDialogOpen, setIsDeleteDialogOpen] = useState(false)
  const [deletingProperty, setDeletingProperty] = useState<RealEstate | null>(
    null,
  )
  const [imageUrls, setImageUrls] = useState<Record<string, string>>({})

  const [imageCacheKeys, setImageCacheKeys] = useState<Record<string, string>>(
    {},
  )

  // Load real estate data
  useEffect(() => {
    let cancelled = false
    const init = async () => {
      setLoadingRE(true)
      try {
        await refreshRealEstate()
      } finally {
        if (!cancelled) setLoadingRE(false)
      }
    }
    init()
    return () => {
      cancelled = true
    }
  }, [refreshRealEstate])

  // Load image URLs for properties that have photos
  useEffect(() => {
    const loadImageUrls = async () => {
      const urlsToLoad: Record<string, string> = {}
      const nextCacheKeys: Record<string, string> = {}

      for (const property of realEstateList) {
        const photoUrl = property.basic_info.photo_url
        if (!photoUrl) {
          continue
        }
        const cacheKey = property.updated_at || String(Date.now())
        const cacheKeyString = String(cacheKey)
        const existingKey = imageCacheKeys[photoUrl]
        if (!existingKey || existingKey !== cacheKeyString) {
          try {
            const url = await getImageUrl(photoUrl, cacheKeyString)
            urlsToLoad[photoUrl] = url
            nextCacheKeys[photoUrl] = cacheKeyString
          } catch (error) {
            console.error("Failed to load image URL:", error)
          }
        }
      }

      if (Object.keys(urlsToLoad).length > 0) {
        setImageUrls(prev => ({ ...prev, ...urlsToLoad }))
        setImageCacheKeys(prev => ({ ...prev, ...nextCacheKeys }))
      }
    }

    if (realEstateList.length > 0) {
      loadImageUrls()
    }
  }, [realEstateList, imageUrls, imageCacheKeys])

  const loadRealEstate = async () => {
    try {
      setLoadingRE(true)
      await refreshRealEstate()
    } catch {
      showToast(t.realEstate.errors.loadFailed, "error")
    } finally {
      setLoadingRE(false)
    }
  }

  const handleAddProperty = () => {
    setEditingProperty(null)
    setIsFormModalOpen(true)
  }

  // Editing is handled via dedicated route /real-estate/:id/edit

  const handleDeleteProperty = (property: RealEstate) => {
    setDeletingProperty(property)
    setIsDeleteDialogOpen(true)
  }

  const confirmDelete = async (removeRelatedFlows: boolean) => {
    if (!deletingProperty?.id) return

    try {
      const request: DeleteRealEstateRequest = {
        remove_related_flows: removeRelatedFlows,
      }

      await deleteRealEstate(deletingProperty.id, request)
      await loadRealEstate()
      showToast(t.realEstate.success.deleted, "success")

      // Refresh flows if related flows were removed
      if (removeRelatedFlows) {
        await refreshFlows()
      }
    } catch {
      showToast(t.realEstate.errors.deleteFailed, "error")
    } finally {
      setIsDeleteDialogOpen(false)
      setDeletingProperty(null)
    }
  }

  const handleFormSuccess = () => {
    setIsFormModalOpen(false)
    setEditingProperty(null)
    loadRealEstate()
  }

  if (loadingRE) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  return (
    <motion.div
      className="space-y-6"
      variants={fadeListContainer}
      initial="hidden"
      animate="show"
    >
      {/* Header */}
      <motion.div
        variants={fadeListItem}
        className="flex items-center justify-between"
      >
        <div className="flex items-center gap-4">
          <Button
            variant="ghost"
            size="sm"
            className="p-1 h-8 w-8"
            onClick={() => navigate(-1)}
          >
            <ArrowLeft size={20} />
          </Button>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
              {t.realEstate.title}
            </h1>
            <PinAssetButton
              assetId="real-estate"
              className="hidden md:inline-flex"
            />
          </div>
        </div>
        <Button
          onClick={handleAddProperty}
          size="sm"
          className="flex items-center gap-2 bg-black dark:bg-white hover:bg-gray-800 dark:hover:bg-gray-200 text-white dark:text-black"
        >
          <Plus className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{t.realEstate.addProperty}</span>
        </Button>
      </motion.div>

      {/* Properties Grid */}
      {realEstateList.length === 0 ? (
        <motion.div variants={fadeListItem}>
          <Card className="hidden overflow-hidden md:block">
            <EmptyState
              icon={Home}
              title={t.investments.noInvestmentsRegistered}
              description={t.realEstate.emptyStateDescription}
              className="py-16"
            />
          </Card>
          <EmptyState
            icon={Home}
            title={t.investments.noInvestmentsRegistered}
            description={t.realEstate.emptyStateDescription}
            className="py-16 md:hidden"
          />
        </motion.div>
      ) : (
        <motion.div variants={fadeListItem} className="space-y-4">
          {realEstateList.some(
            property =>
              property.basic_info.is_rented && property.analysis?.with_vacancy,
          ) && <VacancyToggle className="ml-auto w-fit" />}
          <motion.div
            variants={fadeListContainer}
            className="grid grid-cols-1 lg:grid-cols-2 gap-6 auto-rows-fr"
          >
            {realEstateList.map(property => (
              <motion.div
                key={property.id}
                variants={fadeListItem}
                className="h-full"
              >
                <Card
                  className="overflow-hidden hover:shadow-lg transition-shadow flex flex-col cursor-pointer h-full"
                  onClick={() => navigate(`/real-estate/${property.id}`)}
                >
                  {/* Property Image Header */}
                  <div className="relative h-48">
                    {property.basic_info.photo_url &&
                    imageUrls[property.basic_info.photo_url] ? (
                      <img
                        src={imageUrls[property.basic_info.photo_url]}
                        alt={property.basic_info.name}
                        className="w-full h-48 object-cover select-none"
                        style={{ WebkitTouchCallout: "none" }}
                        draggable={false}
                        onContextMenu={e => e.preventDefault()}
                        onError={e => {
                          const target = e.target as HTMLImageElement
                          target.style.display = "none"
                          const fallback =
                            target.nextElementSibling as HTMLElement
                          if (fallback) fallback.style.display = "flex"
                        }}
                      />
                    ) : null}
                    <div
                      className={`w-full h-48 bg-gray-200 dark:bg-gray-700 flex items-center justify-center ${property.basic_info.photo_url && imageUrls[property.basic_info.photo_url] ? "hidden" : "flex"}`}
                    >
                      <Home className="w-16 h-16 text-gray-500" />
                    </div>

                    {/* Action buttons overlay */}
                    <div className="absolute top-3 right-3 flex items-center gap-2">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={e => {
                          e.stopPropagation()
                          setEditingProperty(property)
                          setIsFormModalOpen(true)
                        }}
                        className="bg-black/30 backdrop-blur-sm text-white hover:bg-black/50 h-9 w-9 p-0"
                      >
                        <Edit className="w-4 h-4" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={e => {
                          e.stopPropagation()
                          handleDeleteProperty(property)
                        }}
                        className="bg-black/30 backdrop-blur-sm text-white hover:bg-red-600/80 h-9 w-9 p-0"
                      >
                        <Trash2 className="w-4 h-4" />
                      </Button>
                    </div>

                    {/* Property badges overlay */}
                    <div className="absolute bottom-3 left-3 flex gap-2">
                      {property.basic_info.is_residence && (
                        <span className="inline-flex items-center px-3 py-1 rounded-full text-sm font-medium bg-black/50 backdrop-blur-sm text-white">
                          {t.realEstate.residence}
                        </span>
                      )}
                      {property.basic_info.is_rented && (
                        <span className="inline-flex items-center px-3 py-1 rounded-full text-sm font-medium bg-black/50 backdrop-blur-sm text-white">
                          {t.realEstate.rented}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Property Content */}
                  <div className="p-6 flex-1 flex flex-col justify-center">
                    <div className="mb-6">
                      <h3 className="font-semibold text-xl text-gray-900 dark:text-white mb-2">
                        {property.basic_info.name}
                      </h3>

                      {property.location.address && (
                        <div className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400 mb-2">
                          <MapPin className="w-4 h-4" />
                          <span>{property.location.address}</span>
                        </div>
                      )}

                      <div className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400 mb-3">
                        <Calendar className="w-4 h-4" />
                        <span>
                          {formatDate(property.purchase_info.date, locale)}
                        </span>
                      </div>

                      {(property.basic_info.bedrooms ||
                        property.basic_info.bathrooms) && (
                        <div className="flex items-center gap-4 text-sm text-gray-600 dark:text-gray-400">
                          {property.basic_info.bedrooms && (
                            <span className="flex items-center gap-1">
                              <Bed className="w-4 h-4" />
                              {property.basic_info.bedrooms}{" "}
                              {t.realEstate.bedrooms}
                            </span>
                          )}
                          {property.basic_info.bathrooms && (
                            <span className="flex items-center gap-1">
                              <Bath className="w-4 h-4" />
                              {property.basic_info.bathrooms}{" "}
                              {t.realEstate.bathrooms}
                            </span>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Enhanced Financial KPIs */}
                    <div className="space-y-4">
                      {/* Market Value - Primary KPI */}
                      <div className="bg-gray-50 dark:bg-gray-900 rounded-lg p-4">
                        <span className="text-sm text-gray-600 dark:text-gray-400 block mb-1">
                          {t.realEstate.estimatedMarketValue}
                        </span>
                        <div className="text-2xl font-bold text-gray-900 dark:text-white">
                          <Sensitive>
                            {formatEstimatedMarketValue(
                              property.valuation_info.estimated_market_value,
                              locale,
                              property.currency,
                            )}
                          </Sensitive>
                        </div>
                      </div>

                      {/* Financial Summary Grid */}
                      {property.basic_info.is_rented && (
                        <div className="grid grid-cols-2 gap-4">
                          <div className="bg-gray-50 dark:bg-gray-900 rounded-lg p-3">
                            <span className="text-xs text-gray-600 dark:text-gray-400 block mb-1">
                              {t.realEstate.initialExpenses}
                            </span>
                            <div className="font-semibold text-gray-900 dark:text-white">
                              <Sensitive>
                                {property.analysis
                                  ? formatCurrency(
                                      property.analysis.own_capital,
                                      locale,
                                      property.currency,
                                    )
                                  : t.common.notAvailable}
                              </Sensitive>
                            </div>
                          </div>
                          <div className="bg-gray-50 dark:bg-gray-900 rounded-lg p-3">
                            <span className="text-xs text-gray-600 dark:text-gray-400 block mb-1">
                              {t.realEstate.analysis.monthlyCashflow}
                            </span>
                            <RentalCashflow
                              analysis={property.analysis}
                              currency={property.currency}
                            />
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </Card>
              </motion.div>
            ))}
          </motion.div>
        </motion.div>
      )}

      {/* Form Modal */}
      <RealEstateFormModal
        isOpen={isFormModalOpen}
        onClose={() => {
          setIsFormModalOpen(false)
          setEditingProperty(null)
        }}
        property={editingProperty}
        onSuccess={handleFormSuccess}
      />

      {/* Delete Confirmation Dialog */}
      <DeletePropertyDialog
        isOpen={isDeleteDialogOpen}
        propertyName={deletingProperty?.basic_info.name || ""}
        onCancel={() => setIsDeleteDialogOpen(false)}
        onConfirm={confirmDelete}
      />
    </motion.div>
  )
}
