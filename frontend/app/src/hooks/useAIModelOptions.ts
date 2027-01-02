import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import { aiEntryKey } from "@/components/ai/aiModelParts"
import { useAppContext } from "@/context/AppContext"
import { getAIModels, getAIProviders, validateAIModel } from "@/services/api"
import {
  AIModelCapability,
  type AIProviderDetails,
  type AIProviderEntry,
  type AITask,
} from "@/types/ai"

export interface AIModelOption {
  entry: AIProviderEntry
  name: string
  /** Null when its provider does not tell. */
  webSearch: boolean | null
}

export interface AIModelGroup {
  provider: string
  options: AIModelOption[]
  state: "loading" | "ready" | "failed"
  /** Whether it takes any model the user writes. */
  customModels: boolean
  /** Whether it has a list of its models, which may not have all of them. */
  listsModels: boolean
}

export interface AIModelOptions {
  /** The connected providers with the models that can do the task, or null
   * until they are known. */
  groups: AIModelGroup[] | null
  /** The models of the settings that can do it, in their order. */
  automatic: AIModelOption[]
  isLoading: boolean
  failed: boolean
  /** Looks for a model the user writes, and gives back null if it will not do. */
  check: (group: AIModelGroup, model: string) => Promise<AIModelOption | null>
}

const NO_ENTRIES: AIProviderEntry[] = []

/** Null when the model is known not to be able to do the task. */
async function checkedOption(
  entry: AIProviderEntry,
  task: AITask,
): Promise<AIModelOption | null> {
  const unchecked = { entry, name: entry.model, webSearch: null }
  try {
    const { valid, name, capabilities } = await validateAIModel(
      entry.provider,
      entry.model,
      task,
      entry.upstreamProvider,
    )
    if (valid) {
      return {
        entry,
        name: name ?? entry.model,
        webSearch: capabilities.includes(AIModelCapability.WEB_SEARCH),
      }
    }
    return name ? null : unchecked
  } catch {
    return unchecked
  }
}

const traits = (provider: AIProviderDetails) => ({
  provider: provider.id,
  customModels: provider.custom_models,
  listsModels: provider.dynamic_models ?? false,
})

async function loadGroup(
  provider: AIProviderDetails,
  configured: AIProviderEntry[],
  task: AITask,
): Promise<AIModelGroup> {
  const listed = (
    provider.dynamic_models
      ? (await getAIModels(provider.id, task)).models
      : provider.recommended_models
  )
    .filter(model => model.eligible !== false)
    .map((model): AIModelOption => ({
      entry: { provider: provider.id, model: model.id },
      name: model.name,
      webSearch: model.web_search ?? null,
    }))
  const known = new Set(listed.map(({ entry }) => aiEntryKey(entry)))
  const others = provider.custom_models
    ? await Promise.all(
        configured
          .filter(
            entry =>
              entry.provider === provider.id &&
              entry.model &&
              !known.has(aiEntryKey(entry)),
          )
          .map(entry => checkedOption(entry, task)),
      )
    : []
  return {
    options: [
      ...others.filter((option): option is AIModelOption => option !== null),
      ...listed,
    ],
    state: "ready",
    ...traits(provider),
  }
}

/** The models of the connected providers that can do a task. */
export function useAIModelOptions(task: AITask): AIModelOptions {
  const { settings } = useAppContext()
  const configured = settings.ai?.providers ?? NO_ENTRIES
  const configuredRef = useRef(configured)
  configuredRef.current = configured
  const configuredKey = configured.map(aiEntryKey).join()
  const [groups, setGroups] = useState<AIModelGroup[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      const { providers } = await getAIProviders(task)
      if (cancelled) return
      const connected = providers.filter(provider => provider.connected)
      setFailed(false)
      setGroups(
        connected.map(provider => ({
          ...traits(provider),
          options: [],
          state: "loading",
        })),
      )
      for (const provider of connected) {
        loadGroup(provider, configuredRef.current, task)
          .catch((error): AIModelGroup => {
            console.error("Error loading the models of a provider:", error)
            return {
              ...traits(provider),
              options: configuredRef.current
                .filter(entry => entry.provider === provider.id)
                .map(entry => ({ entry, name: entry.model, webSearch: null })),
              state: "failed",
            }
          })
          .then(loaded => {
            if (cancelled) return
            setGroups(
              current =>
                current?.map(group =>
                  group.provider === loaded.provider ? loaded : group,
                ) ?? null,
            )
          })
      }
    }
    load().catch(error => {
      console.error("Error loading the AI providers:", error)
      if (cancelled) return
      setGroups([])
      setFailed(true)
    })
    return () => {
      cancelled = true
    }
  }, [task, configuredKey])

  const check = useCallback(
    async ({ provider, listsModels }: AIModelGroup, model: string) => {
      const option = await checkedOption({ provider, model }, task)
      const isKnown = option !== null && option.webSearch !== null
      return isKnown || listsModels ? option : null
    },
    [task],
  )

  return useMemo(() => {
    const options = groups?.flatMap(group => group.options) ?? []
    return {
      groups,
      automatic: configured.flatMap(
        entry =>
          options.find(
            option => aiEntryKey(option.entry) === aiEntryKey(entry),
          ) ?? [],
      ),
      isLoading:
        groups === null || groups.some(({ state }) => state === "loading"),
      failed,
      check,
    }
  }, [groups, configured, failed, check])
}
