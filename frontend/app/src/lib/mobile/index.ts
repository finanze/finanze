import { isNativeMobile } from "@/lib/platform"
import type { GainsTimelineQuery } from "@/types/gainsTimeline"

export async function preinit(): Promise<void> {
  if (!__MOBILE__) return

  const { initializeCapacitorPlatform, applyNativeSafeAreaCssVars } =
    await import("@/lib/capacitor")
  await initializeCapacitorPlatform()
  await applyNativeSafeAreaCssVars()
}

export function init() {
  if (!__MOBILE__) return
  if (!isNativeMobile()) return

  import("@/lib/capacitor/haptics").then(({ loadHapticsDefault }) => {
    loadHapticsDefault()
  })
  import("@/lib/mobile/hapticDetector").then(({ startHapticDetector }) => {
    startHapticDetector()
  })
  import("@/lib/mobile/pressFeedback").then(({ startPressFeedback }) => {
    startPressFeedback()
  })

  // Set up mobile external login API
  if (__CONNECTIONS__) {
    import("@/lib/capacitor/loginHandlers").then(
      ({ promptLogin, onCompletedExternalLogin }) => {
        import("@/lib/externalLogin").then(({ setMobileLoginAPI }) => {
          setMobileLoginAPI({
            requestExternalLogin: (id, req) => promptLogin(id, req || {}),
            onCompletedExternalLogin,
          })
        })
      },
    )

    import("@/lib/capacitor/challengeWindow").then(
      ({ requestChallengeWindow, onChallengeCompleted }) => {
        import("@/lib/challengeWindow").then(({ setMobileChallengeAPI }) => {
          setMobileChallengeAPI({
            requestChallengeWindow,
            onChallengeCompleted,
          })
        })
      },
    )
  }

  import("@/lib/pyodide/init").then(({ ensureCoreInitialized }) => {
    ensureCoreInitialized()
  })
}

export function triggerDeferredInit() {
  if (!__MOBILE__) return
  if (!isNativeMobile()) return

  import("@/lib/pyodide/init").then(({ triggerDeferredInit }) => {
    triggerDeferredInit()
  })
}

export function triggerLazyInit() {
  if (!__MOBILE__) return
  if (!isNativeMobile()) return

  import("@/lib/pyodide/init").then(({ triggerLazyInit }) => {
    triggerLazyInit()
  })
}

export function waitForFeatureFlags(): Promise<void> {
  if (!__MOBILE__) return Promise.resolve()
  if (!isNativeMobile()) return Promise.resolve()

  return import("@/lib/pyodide/init").then(({ waitForFeatureFlags }) =>
    waitForFeatureFlags(),
  )
}

export function waitForFreshFeatureFlags(): Promise<void> {
  if (!__MOBILE__) return Promise.resolve()
  if (!isNativeMobile()) return Promise.resolve()

  return import("@/lib/pyodide/init").then(({ waitForFreshFeatureFlags }) =>
    waitForFreshFeatureFlags(),
  )
}

export function waitForLazyInit(): Promise<void> {
  if (!__MOBILE__) return Promise.resolve()
  if (!isNativeMobile()) return Promise.resolve()

  return import("@/lib/pyodide/init").then(({ waitForLazyInit }) =>
    waitForLazyInit(),
  )
}

export function connectBackgroundWorker(username: string): void {
  if (!__MOBILE__) return
  if (!isNativeMobile()) return

  // Fire-and-forget: must not block backend or frontend.
  import("@/lib/pyodide/init").then(({ connectBackgroundWorker }) => {
    connectBackgroundWorker(username).catch(error => {
      import("@/lib/telemetry").then(({ reportError }) => {
        reportError(error, { phase: "background_worker_connect" })
      })
    })
  })
}

export async function disconnectBackgroundWorker(): Promise<void> {
  if (!__MOBILE__) return
  if (!isNativeMobile()) return

  const { disconnectBackgroundWorker } = await import("@/lib/pyodide/init")
  await disconnectBackgroundWorker()
}

export function isBackgroundUpdateAvailable(): boolean {
  return !!__MOBILE__ && isNativeMobile()
}

export async function backgroundUpdateQuotes<T = unknown>(): Promise<T> {
  const { backgroundUpdateQuotes } = await import("@/lib/pyodide/init")
  return backgroundUpdateQuotes() as Promise<T>
}

export async function backgroundUpdateLoans<T = unknown>(): Promise<T> {
  const { backgroundUpdateLoans } = await import("@/lib/pyodide/init")
  return backgroundUpdateLoans() as Promise<T>
}

export async function backgroundUpdateInstrumentProfiles<T = unknown>(
  force: boolean,
  key?: string,
): Promise<T> {
  const { backgroundUpdateInstrumentProfiles } =
    await import("@/lib/pyodide/init")
  return backgroundUpdateInstrumentProfiles(force, key) as Promise<T>
}

export async function backgroundGetNetworthTimeline<T = unknown>(query?: {
  base_currency?: string
  from_date?: string
  to_date?: string
  no_calculation?: boolean
}): Promise<T> {
  const { backgroundGetNetworthTimeline } = await import("@/lib/pyodide/init")
  return backgroundGetNetworthTimeline(query) as Promise<T>
}

export async function backgroundGetGainsTimeline<T = unknown>(
  query: GainsTimelineQuery,
): Promise<T> {
  const { backgroundGetGainsTimeline } = await import("@/lib/pyodide/init")
  return backgroundGetGainsTimeline(query) as Promise<T>
}

export function hideSplashScreen() {
  if (!__MOBILE__) return
  if (!isNativeMobile()) return

  import("@/lib/capacitor/init").then(({ hideSplashScreen }) => {
    hideSplashScreen()
  })
}

async function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onloadend = () => {
      if (reader.error) {
        reject(reader.error)
        return
      }
      const result = reader.result as string
      const commaIndex = result.indexOf(",")
      resolve(commaIndex >= 0 ? result.slice(commaIndex + 1) : result)
    }
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}

export async function compressImageForUpload(file: File): Promise<File> {
  if (!__MOBILE__) return file
  if (!isNativeMobile()) return file

  try {
    const { ImageProcessor } = await import("@/lib/capacitor/plugins")
    const buffer = await file.arrayBuffer()
    const bytes = new Uint8Array(buffer)
    let binary = ""
    for (let i = 0; i < bytes.length; i++) {
      binary += String.fromCharCode(bytes[i])
    }
    const base64Data = btoa(binary)
    const result = await ImageProcessor.processImage({
      data: base64Data,
      filename: file.name,
      contentType: file.type || "image/jpeg",
    })
    const binaryStr = atob(result.data)
    const resultBytes = new Uint8Array(binaryStr.length)
    for (let i = 0; i < binaryStr.length; i++) {
      resultBytes[i] = binaryStr.charCodeAt(i)
    }
    return new File([resultBytes], result.filename, {
      type: result.contentType,
    })
  } catch {
    return file
  }
}

function isTextFile(
  contentType: string | null | undefined,
  filename: string,
): boolean {
  if (contentType) {
    if (
      contentType.startsWith("text/") ||
      contentType === "application/json" ||
      contentType.includes("csv")
    ) {
      return true
    }
  }
  const ext = filename.split(".").pop()?.toLowerCase()
  return ["csv", "json", "txt", "xml", "html", "md"].includes(ext || "")
}

export async function saveBlobToDevice(params: {
  blob: Blob
  filename: string
  contentType?: string | null
}): Promise<boolean> {
  if (!__MOBILE__) return false
  if (!isNativeMobile()) return false

  try {
    const { Filesystem, Directory, Encoding } =
      await import("@capacitor/filesystem")
    const { Share } = await import("@capacitor/share")

    const safeName = params.filename?.trim() || "export"
    const path = `finanze/${safeName}`

    const mimeType = params.contentType || params.blob.type
    if (isTextFile(mimeType, safeName)) {
      const text = await params.blob.text()
      await Filesystem.writeFile({
        path,
        data: text,
        directory: Directory.Documents,
        encoding: Encoding.UTF8,
        recursive: true,
      })
    } else {
      const base64Data = await blobToBase64(params.blob)
      await Filesystem.writeFile({
        path,
        data: base64Data,
        directory: Directory.Documents,
        recursive: true,
      })
    }

    const uri = await Filesystem.getUri({
      path,
      directory: Directory.Documents,
    })

    await Share.share({
      title: safeName,
      url: uri.uri,
    })

    return true
  } catch {
    return false
  }
}

export async function openInAppBrowser(url: string): Promise<void> {
  if (!isNativeMobile()) return
  const { Browser } = await import("@capacitor/browser")
  await Browser.open({ url })
}

export async function closeInAppBrowser(): Promise<void> {
  if (!isNativeMobile()) return
  const { Browser } = await import("@capacitor/browser")
  await Browser.close()
}
