import type { Translations } from "@/i18n"
import type { FetchResponse } from "@/types"

type FetchDetails = FetchResponse["details"]

export const hasMissingData = (details: FetchDetails): boolean =>
  Boolean(details?.failedFeatures?.length || details?.failedProducts?.length)

// Everything that was asked for came, but for some investments of a product
export const missesOnlyProducts = (details: FetchDetails): boolean =>
  Boolean(details?.failedProducts?.length) &&
  !details?.failedFeatures?.length &&
  !details?.blocked

export const formatPartialFetchMessage = (
  t: Translations,
  entityName: string,
  details: FetchDetails,
): string => {
  const messages: string[] = []
  if (details?.failedFeatures?.length) {
    const features = details.failedFeatures.map(
      feature => t.features[feature] || feature,
    )
    messages.push(
      t.errors.PARTIALLY_COMPLETED_FEATURES.replace(
        "{features}",
        features.join(", "),
      ),
    )
  }
  if (details?.failedProducts?.length) {
    const products = details.failedProducts.map(
      product => t.enums.productType[product] || product,
    )
    messages.push(
      t.errors.PARTIALLY_COMPLETED_PRODUCTS.replace(
        "{products}",
        products.join(", "),
      ),
    )
  }
  if (messages.length === 0) {
    messages.push(t.errors.PARTIALLY_COMPLETED)
  }
  if (details?.blocked) {
    messages.push(t.errors.BLOCKED)
  }
  return messages.join(" ").replace(/\{entity\}/g, entityName)
}
