import type { ExternalIntegration, ExternalIntegrationFamily } from "@/types"

type IntegrationName = Pick<ExternalIntegration, "id" | "name">
type IntegrationTranslations = {
  settings: {
    integration: Record<
      string,
      { name?: string; description?: string; hint?: object }
    >
    aiProviderFamilies: Record<string, string>
    aiProviderMethods: Record<string, string>
  }
}

export function getIntegrationName(
  translations: IntegrationTranslations,
  integrationId: string,
  integration?: IntegrationName,
) {
  const copy = translations.settings.integration[integrationId]
  return copy?.name?.trim() || integration?.name.trim() || integrationId
}

export function getIntegrationFamilyName(
  translations: IntegrationTranslations,
  family: ExternalIntegrationFamily,
) {
  return (
    translations.settings.aiProviderFamilies[family.id]?.trim() ||
    family.name.trim() ||
    family.id
  )
}

export function getIntegrationMethodName(
  translations: IntegrationTranslations,
  integrationId: string,
  integration?: IntegrationName,
) {
  return (
    translations.settings.aiProviderMethods[integrationId]?.trim() ||
    getIntegrationName(translations, integrationId, integration)
  )
}

export type IntegrationHintPart =
  | { type: "text"; value: string }
  | { type: "link"; label: string; url: string }
  | { type: "copylink"; label: string; url: string }

export const parseIntegrationHintParts = (
  rawParts: unknown,
): IntegrationHintPart[] | undefined => {
  if (!Array.isArray(rawParts)) {
    return undefined
  }

  const parsed = rawParts
    .map(part => {
      if (typeof part === "string") {
        return part.trim() ? ({ type: "text", value: part } as const) : null
      }

      if (!part || typeof part !== "object") {
        return null
      }

      const data = part as Record<string, unknown>
      const type = typeof data.type === "string" ? data.type : undefined

      if (type === "copylink") {
        const label = typeof data.label === "string" ? data.label.trim() : ""
        const url = typeof data.url === "string" ? data.url.trim() : ""
        return label && url ? ({ type: "copylink", label, url } as const) : null
      }

      if (type === "link") {
        const label = typeof data.label === "string" ? data.label.trim() : ""
        const url = typeof data.url === "string" ? data.url.trim() : ""
        return label && url ? ({ type: "link", label, url } as const) : null
      }

      const value = typeof data.value === "string" ? data.value : undefined

      return value && value.trim() ? ({ type: "text", value } as const) : null
    })
    .filter(Boolean) as IntegrationHintPart[]

  return parsed.length > 0 ? parsed : undefined
}

/** The hint of an integration as one paragraph, if it is written that way. */
export function getIntegrationHintParts(
  translations: IntegrationTranslations,
  integrationId: string,
) {
  const hint: { parts?: unknown } | undefined =
    translations.settings.integration[integrationId]?.hint
  return parseIntegrationHintParts(hint?.parts)
}
