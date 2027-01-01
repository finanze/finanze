import { useCallback, useEffect, useRef, useState } from "react"
import { getHistoric } from "@/services/api"
import type { AlternativeEntry } from "@/types/historic"
import { ProductType, type EntitiesPosition } from "@/types/position"
import { indexOngoingEntries } from "@/utils/alternatives"

const PAGE_SIZE = 100
const MAX_PAGES = 10

const NO_ENTRIES = new Map<string, AlternativeEntry>()

/** The records of the alternative investments still held, which tell what they
 * already paid back. Without them the page only knows the capital recovered.
 * They are read again whenever the positions change. */
export function useOngoingAlternatives(
  enabled: boolean,
  positions: EntitiesPosition | null,
) {
  const [entries, setEntries] = useState(NO_ENTRIES)
  const requestRef = useRef(0)

  const reload = useCallback(async () => {
    const request = ++requestRef.current
    const loaded: AlternativeEntry[] = []
    try {
      for (let page = 1; page <= MAX_PAGES; page++) {
        const response = await getHistoric({
          product_types: [ProductType.ALTERNATIVE],
          page,
          limit: PAGE_SIZE,
        })
        loaded.push(...(response.entries as AlternativeEntry[]))
        if (response.entries.length < PAGE_SIZE) break
      }
      if (request === requestRef.current) {
        setEntries(indexOngoingEntries(loaded))
      }
    } catch (error) {
      console.error("Failed to load what alternatives paid back", error)
    }
  }, [])

  useEffect(() => {
    if (enabled) reload()
  }, [enabled, positions, reload])

  return entries
}
