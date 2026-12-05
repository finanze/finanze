import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"
import { createGoal, deleteGoal, getGoals, updateGoal } from "@/services/api"
import { useI18n } from "@/i18n"
import type { ProductType } from "@/types/position"
import { GoalMetric, type Goal, type GoalRequest } from "@/types/goal"
import {
  computeGoalProgress,
  createGoalValues,
  goalScopeKey,
  type GoalAssetValue,
  type GoalProgress,
} from "@/utils/goalProgress"
import { useAppContext } from "./AppContext"
import { useFinancialData } from "./FinancialDataContext"

interface GoalsContextType {
  goals: Goal[]
  loaded: boolean
  ensureLoaded: () => void
  saveGoal: (request: GoalRequest, goalId?: string) => Promise<void>
  removeGoal: (goalId: string) => Promise<void>
  getProgress: (
    productType: ProductType,
    assetKey?: string | null,
  ) => GoalProgress | undefined
  getAssetProgress: (productType: ProductType) => GoalProgress[]
  getCategoryValue: (productType: ProductType) => number
  getAssetValue: (
    productType: ProductType,
    assetKey: string,
  ) => GoalAssetValue | null
}

const GoalsContext = createContext<GoalsContextType | undefined>(undefined)

export function GoalsProvider({ children }: { children: ReactNode }) {
  const { locale } = useI18n()
  const { positionsData } = useFinancialData()
  const { settings, exchangeRates } = useAppContext()
  const [goals, setGoals] = useState<Goal[]>([])
  const [loaded, setLoaded] = useState(false)
  const inflightRef = useRef<Promise<void> | null>(null)
  const baseCurrency = settings.general.defaultCurrency
  const weightUnit = settings.general.defaultCommodityWeightUnit

  const refreshGoals = useCallback(async () => {
    if (inflightRef.current) return inflightRef.current
    const request = getGoals()
      .then(response => {
        setGoals(response)
        setLoaded(true)
      })
      .catch(error => {
        console.error("Error fetching goals:", error)
      })
      .finally(() => {
        inflightRef.current = null
      })
    inflightRef.current = request
    return request
  }, [])

  const ensureLoaded = useCallback(() => {
    if (!loaded && !inflightRef.current) {
      void refreshGoals()
    }
  }, [loaded, refreshGoals])

  const tracksContributions = goals.some(
    goal => goal.metric === GoalMetric.CONTRIBUTED,
  )
  const seenPositions = useRef(positionsData)
  useEffect(() => {
    if (seenPositions.current === positionsData) return
    seenPositions.current = positionsData
    if (tracksContributions) void refreshGoals()
  }, [positionsData, tracksContributions, refreshGoals])

  const saveGoal = useCallback(
    async (request: GoalRequest, goalId?: string) => {
      if (goalId) {
        await updateGoal(goalId, request)
      } else {
        const created = await createGoal(request)
        setGoals(current => [...current, created])
      }
      if (goalId || request.metric === GoalMetric.CONTRIBUTED) {
        await refreshGoals()
      }
    },
    [refreshGoals],
  )

  const removeGoal = useCallback(async (goalId: string) => {
    await deleteGoal(goalId)
    setGoals(current => current.filter(goal => goal.id !== goalId))
  }, [])

  const values = useMemo(
    () =>
      createGoalValues(
        positionsData,
        locale,
        baseCurrency,
        exchangeRates,
        weightUnit,
      ),
    [positionsData, locale, baseCurrency, exchangeRates, weightUnit],
  )

  const progressByScope = useMemo(() => {
    const progress = new Map<string, GoalProgress>()
    goals.forEach(goal =>
      progress.set(
        goalScopeKey(goal.product_type, goal.asset_key),
        computeGoalProgress(goal, values, baseCurrency, exchangeRates),
      ),
    )
    return progress
  }, [goals, values, baseCurrency, exchangeRates])

  const value = useMemo<GoalsContextType>(
    () => ({
      goals,
      loaded,
      ensureLoaded,
      saveGoal,
      removeGoal,
      getProgress: (productType, assetKey) =>
        progressByScope.get(goalScopeKey(productType, assetKey)),
      getAssetProgress: productType =>
        [...progressByScope.values()].filter(
          progress =>
            progress.goal.product_type === productType &&
            progress.goal.asset_key,
        ),
      getCategoryValue: values.category,
      getAssetValue: values.asset,
    }),
    [
      goals,
      loaded,
      ensureLoaded,
      saveGoal,
      removeGoal,
      progressByScope,
      values,
    ],
  )

  return <GoalsContext.Provider value={value}>{children}</GoalsContext.Provider>
}

export function useGoals() {
  const context = useContext(GoalsContext)
  if (context === undefined) {
    throw new Error("useGoals must be used within a GoalsProvider")
  }
  const { ensureLoaded } = context
  useEffect(() => {
    ensureLoaded()
  }, [ensureLoaded])
  return context
}
