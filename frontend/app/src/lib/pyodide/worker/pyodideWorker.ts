import { loadPyodide, type PyodideInterface } from "pyodide"
import { readModuleBundle, type BundledFile } from "./moduleBundle"
// The *_shared bundles hold what both workers use (scripts/bundle-python.js)
import stageBundles from "./stageBundles.json"

// Earlier versions copied every Pyodide file here. They already ship inside the
// app, and the copies outlived app updates.
async function deleteOldAssetCaches(): Promise<void> {
  for (const name of await caches.keys()) {
    if (name.startsWith("pyodide-cache-")) await caches.delete(name)
  }
}

type RequestMessage = {
  kind: "req"
  id: number
  action: string
  payload?: any
}

type ResponseMessage = {
  kind: "res"
  id: number
  ok: boolean
  result?: any
  error?: { message: string; name?: string; stack?: string }
}

type EventMessage =
  | { kind: "event"; event: "stdout" | "stderr"; text: string }
  | {
      kind: "event"
      event: "log"
      level: "debug" | "info" | "warn" | "error"
      data: any[]
    }

let pyodide: PyodideInterface | null = null

let nextMainRequestId = 1
const mainPending = new Map<
  number,
  { resolve: (value: any) => void; reject: (error: any) => void }
>()

function postEvent(message: EventMessage): void {
  ;(self as any).postMessage(message)
}

function sanitizeForPostMessage(
  value: any,
  seen = new WeakMap<object, any>(),
): any {
  if (value === null || value === undefined) return value

  const t = typeof value
  if (t === "string" || t === "number" || t === "boolean") return value
  if (t === "bigint") return value.toString()

  if (value instanceof ArrayBuffer) return value
  if (ArrayBuffer.isView(value)) return value

  if (t !== "object") return value

  // Fast path: if it already clones, keep it.
  try {
    structuredClone(value)
    return value
  } catch {
    // continue
  }

  // Pyodide proxies usually implement toJs()
  const maybeToJs = (value as any)?.toJs
  if (typeof maybeToJs === "function") {
    try {
      const converted = maybeToJs.call(value, {
        create_proxies: false,
        dict_converter: Object.fromEntries,
      })
      return sanitizeForPostMessage(converted, seen)
    } catch {
      // continue
    }
  }

  if (Array.isArray(value)) {
    return value.map(v => sanitizeForPostMessage(v, seen))
  }

  if (seen.has(value)) return seen.get(value)
  const out: any = {}
  seen.set(value, out)

  for (const [k, v] of Object.entries(value)) {
    out[k] = sanitizeForPostMessage(v, seen)
  }

  // Last resort: JSON roundtrip.
  try {
    structuredClone(out)
    return out
  } catch {
    try {
      return JSON.parse(JSON.stringify(out))
    } catch {
      return String(value)
    }
  }
}

function serializeError(error: any): {
  message: string
  name?: string
  stack?: string
} {
  if (!error) return { message: "Unknown error" }
  if (typeof error === "string") return { message: error }
  return {
    message: error.message ?? String(error),
    name: error.name,
    stack: error.stack,
  }
}

function postResponse(
  id: number,
  ok: boolean,
  result?: any,
  error?: any,
): void {
  const msg: ResponseMessage = ok
    ? { kind: "res", id, ok: true, result: sanitizeForPostMessage(result) }
    : { kind: "res", id, ok: false, error: serializeError(error) }
  ;(self as any).postMessage(msg)
}

function isPyProxy(
  value: unknown,
): value is { toJs: (options?: any) => unknown; destroy: () => void } {
  return (
    !!value &&
    typeof value === "object" &&
    "toJs" in (value as any) &&
    typeof (value as any).toJs === "function" &&
    "destroy" in (value as any) &&
    typeof (value as any).destroy === "function"
  )
}

function convertPyResult(value: any): any {
  if (!isPyProxy(value)) return value

  try {
    const converted = value.toJs({
      create_proxies: false,
      dict_converter: Object.fromEntries,
    })
    value.destroy()

    // JSON roundtrip ensures clean JS objects without any Pyodide proxy remnants
    // This matches the main-thread behavior where results naturally serialize cleanly
    try {
      return JSON.parse(JSON.stringify(converted))
    } catch {
      return converted
    }
  } catch {
    return value
  }
}

async function requestMain(method: string, args: any[]): Promise<any> {
  const id = nextMainRequestId++
  const message: RequestMessage = {
    kind: "req",
    id,
    action: "callMain",
    payload: { method, args: sanitizeForPostMessage(args) },
  }

  const promise = new Promise<any>((resolve, reject) => {
    mainPending.set(id, { resolve, reject })
  })

  ;(self as any).postMessage(message)
  return promise
}

function createMainProxy(methodPrefix: string): any {
  return new Proxy(
    {},
    {
      get(_target, prop) {
        if (prop === "then") {
          return undefined
        }

        const propName = String(prop)
        return (...args: any[]) =>
          requestMain(`${methodPrefix}.${propName}`, args)
      },
    },
  )
}

const PYTHON_ROOT = "/python"

async function fetchBundle(name: string): Promise<BundledFile[]> {
  const url = `${PYTHON_ROOT}/bundle_${name}.bin`
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(
      `Failed to load ${url}: ${response.status} ${response.statusText}. ` +
        "Run: pnpm -C frontend/app build:python",
    )
  }
  return readModuleBundle(await response.arrayBuffer())
}

async function loadModules(stage: keyof typeof stageBundles): Promise<void> {
  if (!pyodide) throw new Error("Pyodide not initialized")

  const bundles = await Promise.all(stageBundles[stage].map(fetchBundle))

  const { FS } = pyodide
  const createdDirs = new Set<string>()
  for (const { path, data } of bundles.flat()) {
    const target = `${PYTHON_ROOT}/${path}`
    const dir = target.substring(0, target.lastIndexOf("/"))
    if (!createdDirs.has(dir)) {
      FS.mkdirTree(dir)
      createdDirs.add(dir)
    }
    FS.writeFile(target, data, { canOwn: true })
  }

  await pyodide.runPythonAsync(
    [
      "import importlib, sys",
      `for path in ("${PYTHON_ROOT}", "${PYTHON_ROOT}/finanze"):`,
      "    if path not in sys.path: sys.path.insert(0, path)",
      "importlib.invalidate_caches()",
      "import dataclass_code",
      `dataclass_code.load_saved(${JSON.stringify(stageBundles[stage])})`,
    ].join("\n"),
  )
}

async function runRequirements(install: string): Promise<void> {
  if (!pyodide) throw new Error("Pyodide not initialized")

  await pyodide.runPythonAsync(
    `import mobile_requirements\nawait mobile_requirements.${install}()`,
  )
}

async function installMobileRequirements(): Promise<void> {
  // The list of packages to install comes with the core modules
  await loadModules("core")
  await runRequirements("install")
}

async function installDeferredRequirements(): Promise<void> {
  await runRequirements("install_deferred")
}

async function loadAppModules(): Promise<void> {
  if (!pyodide) throw new Error("Pyodide not initialized")

  await pyodide.runPythonAsync("import init")
}

async function loadDeferredModules(): Promise<void> {
  await loadModules("deferred")
}

async function installLazyRequirements(): Promise<void> {
  await runRequirements("install_lazy")
}

async function loadLazyModules(): Promise<void> {
  await loadModules("lazy")
}

async function installBackgroundRequirements(): Promise<void> {
  // This worker never loads the core modules, so it brings its own list
  await loadModules("background")
  await runRequirements("install_background")
}

async function loadBackgroundModules(): Promise<void> {
  if (!pyodide) throw new Error("Pyodide not initialized")

  await pyodide.runPythonAsync("import init_background")
}

function registerWorkerBridge(): void {
  ;(self as any).window = self

  const sqlite = {
    openDatabase: (...args: any[]) =>
      requestMain("jsBridge.sqlite.openDatabase", args),
    executeSql: (...args: any[]) =>
      requestMain("jsBridge.sqlite.executeSql", args),
    querySql: (...args: any[]) => requestMain("jsBridge.sqlite.querySql", args),
    executeTransaction: (...args: any[]) =>
      requestMain("jsBridge.sqlite.executeTransaction", args),
    executeBatch: (...args: any[]) =>
      requestMain("jsBridge.sqlite.executeBatch", args),
    closeDatabase: (...args: any[]) =>
      requestMain("jsBridge.sqlite.closeDatabase", args),
    setEncryptionKey: (...args: any[]) =>
      requestMain("jsBridge.sqlite.setEncryptionKey", args),
    exportDatabaseToStaging: (...args: any[]) =>
      requestMain("jsBridge.sqlite.exportDatabaseToStaging", args),
    importDatabaseFromStaging: (...args: any[]) =>
      requestMain("jsBridge.sqlite.importDatabaseFromStaging", args),
    deleteDatabase: (...args: any[]) =>
      requestMain("jsBridge.sqlite.deleteDatabase", args),
  }

  const preferences = {
    get: (...args: any[]) => requestMain("jsBridge.preferences.get", args),
    set: (...args: any[]) => requestMain("jsBridge.preferences.set", args),
    remove: (...args: any[]) =>
      requestMain("jsBridge.preferences.remove", args),
    clear: (...args: any[]) => requestMain("jsBridge.preferences.clear", args),
  }

  const filesystem = {
    writeFile: (...args: any[]) =>
      requestMain("jsBridge.filesystem.writeFile", args),
    readFile: (...args: any[]) =>
      requestMain("jsBridge.filesystem.readFile", args),
    deleteFile: (...args: any[]) =>
      requestMain("jsBridge.filesystem.deleteFile", args),
    fileExists: (...args: any[]) =>
      requestMain("jsBridge.filesystem.fileExists", args),
    getFileUri: (...args: any[]) =>
      requestMain("jsBridge.filesystem.getFileUri", args),
    createDirectory: (...args: any[]) =>
      requestMain("jsBridge.filesystem.createDirectory", args),
  }

  const yahooFinance = {
    lookup: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.lookup", args),
    getInstrumentInfo: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.getInstrumentInfo", args),
    getHistory: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.getHistory", args),
    getSplits: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.getSplits", args),
    getDividends: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.getDividends", args),
    searchSymbols: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.searchSymbols", args),
    getProfile: (...args: any[]) =>
      requestMain("jsBridge.yahooFinance.getProfile", args),
  }

  const telemetry = {
    capture: (...args: any[]) =>
      requestMain("jsBridge.telemetry.capture", args),
  }

  ;(self as any).jsBridge = {
    sqlite,
    preferences,
    filesystem,
    yahooFinance,
    telemetry,
  }
  ;(self as any).FileTransfer = createMainProxy("FileTransfer")
  ;(self as any).BackupProcessor = createMainProxy("BackupProcessor")
  ;(self as any).PdfRenderer = createMainProxy("PdfRenderer")
  ;(self as any).NativeCookies = createMainProxy("NativeCookies")
  ;(self as any).TlsHttp = createMainProxy("TlsHttp")
  ;(self as any).Capacitor = {
    Plugins: {
      NativeCookies: (self as any).NativeCookies,
      CapacitorHttp: createMainProxy("Capacitor.Plugins.CapacitorHttp"),
    },
  }
}

async function callPythonFunction(
  modulePath: string,
  functionName: string,
  args: any[],
): Promise<any> {
  if (!pyodide) throw new Error("Pyodide not initialized")

  // Use JSON serialization for args - same approach as main thread mode
  // This avoids complex Pyodide proxy conversion issues
  const argsJson = JSON.stringify(args)
  const escapedArgsJson = argsJson.replace(/\\/g, "\\\\").replace(/'/g, "\\'")

  const code = `
import json
import inspect
import ${modulePath}
args = json.loads('${escapedArgsJson}')
result = ${modulePath}.${functionName}(*args)
if inspect.isawaitable(result):
    result = await result
result
`

  const raw = await pyodide.runPythonAsync(code)
  return convertPyResult(raw)
}

;(self as any).onmessage = async (event: MessageEvent) => {
  const msg = event.data

  if (msg?.kind === "res" && typeof msg.id === "number") {
    const pending = mainPending.get(msg.id)
    if (!pending) return
    mainPending.delete(msg.id)

    if (msg.ok) pending.resolve(msg.result)
    else
      pending.reject(
        Object.assign(
          new Error(msg.error?.message ?? "Worker call failed"),
          msg.error,
        ),
      )
    return
  }

  if (msg?.kind !== "req" || typeof msg.id !== "number") {
    return
  }

  const { id, action, payload } = msg as RequestMessage

  try {
    if (action === "init") {
      const indexURL =
        typeof payload?.indexURL === "string" ? payload.indexURL : "/pyodide/"

      pyodide = await loadPyodide({
        indexURL,
        stdout: (text: string) =>
          postEvent({ kind: "event", event: "stdout", text }),
        stderr: (text: string) =>
          postEvent({ kind: "event", event: "stderr", text }),
      })

      registerWorkerBridge()

      if (payload?.installMobileRequirements) {
        await installMobileRequirements()
        deleteOldAssetCaches().catch(e => {
          console.warn("[Pyodide] Failed to delete the old asset caches", e)
        })
      }

      postResponse(id, true, { ok: true })
      return
    }

    if (!pyodide) {
      throw new Error("Pyodide not initialized")
    }

    if (action === "loadAppModules") {
      await loadAppModules()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "loadDeferredModules") {
      await loadDeferredModules()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "installDeferredRequirements") {
      await installDeferredRequirements()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "installLazyRequirements") {
      await installLazyRequirements()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "loadLazyModules") {
      await loadLazyModules()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "installBackgroundRequirements") {
      await installBackgroundRequirements()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "loadBackgroundModules") {
      await loadBackgroundModules()
      postResponse(id, true, { ok: true })
      return
    }

    if (action === "callPythonFunction") {
      const result = await callPythonFunction(
        String(payload?.modulePath ?? ""),
        String(payload?.functionName ?? ""),
        Array.isArray(payload?.args) ? payload.args : [],
      )
      postResponse(id, true, result)
      return
    }

    if (action === "runPythonAsync") {
      const raw = await pyodide.runPythonAsync(String(payload?.code ?? ""))
      postResponse(id, true, convertPyResult(raw))
      return
    }

    if (action === "runPython") {
      const raw = pyodide.runPython(String(payload?.code ?? ""))
      postResponse(id, true, convertPyResult(raw))
      return
    }

    postResponse(id, false, undefined, new Error(`Unknown action: ${action}`))
  } catch (e) {
    postResponse(id, false, undefined, e)
  }
}
