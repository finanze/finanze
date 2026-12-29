import { useState } from "react"

import { useAppContext } from "@/context/AppContext"
import { useCalculations, useSessionState } from "@/context/CalculationsContext"
import { useI18n } from "@/i18n"
import type {
  SavedCalculation,
  SavedCalculationType,
  SavedData,
} from "@/types/savedCalculation"

/** Which of the saved ones is on the screen, and how it was then. */
interface Opened {
  id: string | null
  /** Null once deleted, so it counts as not saved. */
  fingerprint: string | null
  /** Null while it is the one of the settings. */
  currency: string | null
}

interface SavedCalculationOptions<D extends object> {
  type: SavedCalculationType
  /** What is on the screen now. */
  data: D
  /** The same with what it takes from the settings, as they may change. */
  settled?: D
  blank: () => D
  /** From what was saved, maybe by a version with fewer fields. */
  restore: (saved: D) => D
  /** Equal while there is nothing new to save. */
  fingerprintOf: (data: D) => string
  onLoad: (data: D) => void
}

export type SavedCalculationControls = ReturnType<typeof useSavedCalculation>

/** Saves what is typed in a calculator and brings it back. */
export function useSavedCalculation<D extends object>({
  type,
  data,
  settled = data,
  blank,
  restore,
  fingerprintOf,
  onLoad,
}: SavedCalculationOptions<D>) {
  const { t } = useI18n()
  const { settings, showToast } = useAppContext()
  const calculations = useCalculations()
  const fingerprint = fingerprintOf(data)
  const [opened, setOpened] = useSessionState<Opened>(`${type}.opened`, {
    id: null,
    fingerprint,
    currency: null,
  })
  const [isBusy, setIsBusy] = useState(false)

  const saved = calculations.saved
    .filter(calculation => calculation.type === type)
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
  const current = saved.find(({ id }) => id === opened.id)
  const currency = opened.currency ?? settings.general.defaultCurrency

  const load = (next: D, id: string | null, nextCurrency: string | null) => {
    onLoad(next)
    setOpened({
      id,
      fingerprint: fingerprintOf(next),
      currency: nextCurrency,
    })
  }

  /** Whether it worked, telling the user when it did not. */
  const attempt = async (action: () => Promise<void>, error: string) => {
    setIsBusy(true)
    try {
      await action()
      return true
    } catch (reason) {
      console.error(error, reason)
      showToast(error, "error")
      return false
    } finally {
      setIsBusy(false)
    }
  }

  const texts = t.calculations.saved

  return {
    currency,
    saved,
    status: calculations.status,
    refresh: calculations.refresh,
    current,
    isDirty: opened.fingerprint !== fingerprint,
    isBusy,
    open: (calculation: SavedCalculation) => {
      const { currency: savedCurrency, ...savedData } =
        calculation.data as SavedData<D>
      load(restore(savedData as unknown as D), calculation.id, savedCurrency)
    },
    startNew: () => load(blank(), null, null),
    /** Over the one that is open, or as a new one when it gets a name. */
    save: (name?: string) =>
      attempt(async () => {
        const isNew = name !== undefined || !current
        const stored = await calculations.save(
          {
            type,
            name: name ?? current?.name ?? "",
            data: { ...settled, currency },
          },
          isNew ? undefined : current.id,
        )
        // unless another one was opened meanwhile
        setOpened(previous =>
          previous === opened
            ? { id: stored.id, fingerprint, currency }
            : previous,
        )
        showToast(texts.saved, "success")
      }, texts.errors.save),
    rename: ({ id, data: savedData }: SavedCalculation, name: string) =>
      attempt(async () => {
        await calculations.save({ type, name, data: savedData }, id)
      }, texts.errors.save),
    remove: ({ id }: SavedCalculation) =>
      attempt(async () => {
        await calculations.remove(id)
        if (id === opened.id) {
          setOpened({ ...opened, id: null, fingerprint: null })
        }
      }, texts.errors.delete),
  }
}
