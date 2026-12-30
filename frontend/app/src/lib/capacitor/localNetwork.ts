import { Capacitor, registerPlugin } from "@capacitor/core"

interface LocalNetworkPlugin {
  requestAccess(): Promise<void>
}

const LocalNetwork = registerPlugin<LocalNetworkPlugin>("LocalNetwork")

const PRIVATE_IPV4 =
  /^(?=\d+(\.\d+){3}$)(10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)/
const PRIVATE_IPV6 = /^\[(f[cd]|fe[89ab])/
const LOCAL_NAME =
  /(^[^.:]+|\.(local|lan|home|internal|localdomain|home\.arpa))$/

export function isLocalNetworkUrl(url: string): boolean {
  let host: string
  try {
    host = new URL(url).hostname.toLowerCase()
  } catch {
    return false
  }
  if (host === "localhost") return false
  return (
    PRIVATE_IPV4.test(host) || PRIVATE_IPV6.test(host) || LOCAL_NAME.test(host)
  )
}

/** Without this Android 17 drops the request; iOS asks by itself. */
export async function ensureLocalNetworkAccess(url: unknown): Promise<void> {
  if (Capacitor.getPlatform() !== "android") return
  if (typeof url !== "string" || !isLocalNetworkUrl(url)) return
  try {
    await LocalNetwork.requestAccess()
  } catch (error) {
    console.error("Failed to request local network access:", error)
  }
}
