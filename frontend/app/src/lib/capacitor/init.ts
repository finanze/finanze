import { Capacitor } from "@capacitor/core"
import { SplashScreen } from "@capacitor/splash-screen"
import { Device } from "@capacitor/device"
import { PlatformInfo, PlatformType } from "@/types"
import "./plugins"

function setupGlobalErrorHandlers(): void {
  window.addEventListener("error", event => {
    const err: any = (event as any).error
    if (err?.stack) {
      console.error("Global error:", err.stack)
    } else {
      console.error("Global error:", event.message)
    }
  })

  window.addEventListener("unhandledrejection", event => {
    const reason: any = (event as any).reason
    if (reason?.stack) {
      console.error("Unhandled rejection:", reason.stack)
    } else {
      console.error("Unhandled rejection:", reason)
    }
  })
}

export async function initializeCapacitorPlatform(): Promise<void> {
  setupGlobalErrorHandlers()

  if (!Capacitor.isNativePlatform()) {
    return
  }

  const platform = Capacitor.getPlatform()

  let platformType: PlatformType
  switch (platform) {
    case "ios":
      platformType = PlatformType.IOS
      break
    case "android":
      platformType = PlatformType.ANDROID
      break
    default:
      platformType = PlatformType.WEB
  }

  let osVersion: string | undefined
  let webViewVersion: string | null = null
  try {
    const deviceInfo = await Device.getInfo()
    osVersion = deviceInfo.osVersion
    webViewVersion = deviceInfo.webViewVersion
  } catch {
    osVersion = undefined
  }

  const MIN_WEBVIEW_VERSION = 95
  let unsupportedWebView = false
  if (platformType === PlatformType.ANDROID && webViewVersion) {
    const major = parseInt(webViewVersion.split(".")[0], 10)
    if (!isNaN(major) && major < MIN_WEBVIEW_VERSION) {
      unsupportedWebView = true
    }
  }

  const info: PlatformInfo = {
    type: platformType,
    osVersion,
    webViewVersion,
    unsupportedWebView,
  }

  window.platform = info
}

export function isCapacitorNative(): boolean {
  return Capacitor.isNativePlatform()
}

export function hideSplashScreen() {
  if (!isCapacitorNative()) return

  const hide = () => SplashScreen.hide({ fadeOutDuration: 0 })
  // Let the page draw first; on Android it only draws once this is hidden
  if (Capacitor.getPlatform() === "ios") {
    requestAnimationFrame(() => requestAnimationFrame(hide))
  } else {
    hide()
  }
}
