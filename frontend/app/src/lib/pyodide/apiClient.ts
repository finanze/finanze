import type { ApiServerInfo } from "../../services/api"
import type { ApiClient, HelperOptions } from "../../services/apiClient"
import { callPythonFunction } from "@/lib/pyodide"
import { appConsole } from "@/lib/capacitor/appConsole"
import { ensureInitialized, withApiPrefix } from "@/lib/pyodide/init"
import { jsBridge } from "@/lib/pyodide/bridge"

function logInfo(message: string, data?: any) {
  if (data === undefined) {
    appConsole.info(`[PyodideApiClient] ${message}`)
    return
  }
  appConsole.info(`[PyodideApiClient] ${message}`, data)
}

function logDebug(message: string, data?: any) {
  if (data === undefined) {
    appConsole.debug(`[PyodideApiClient] ${message}`)
    return
  }
  appConsole.debug(`[PyodideApiClient] ${message}`, data)
}

interface PythonResponse {
  status: number
  data?: any
  json?: string
  headers: Record<string, string>
}

function responseBody(response: PythonResponse): any {
  return typeof response.json === "string"
    ? JSON.parse(response.json)
    : response.data
}

export class PyodideApiClient implements ApiClient {
  async getApiServerInfo(): Promise<ApiServerInfo> {
    return {
      isCustomServer: false,
      serverDisplay: null,
      baseUrl: "/",
    }
  }

  async refreshApiBaseUrl(): Promise<void> {}

  setSessionToken(): void {}

  async get<T>(path: string, options?: HelperOptions): Promise<T> {
    return this.request("GET", path, undefined, options)
  }

  async post<T>(path: string, body?: any, options?: HelperOptions): Promise<T> {
    return this.request("POST", path, body, options)
  }

  async put<T>(path: string, body?: any, options?: HelperOptions): Promise<T> {
    return this.request("PUT", path, body, options)
  }

  async delete<T>(
    path: string,
    bodyOrOptions?: any,
    options?: HelperOptions,
  ): Promise<T> {
    let body = undefined
    let opts = options

    if (bodyOrOptions && !options && !this.isHelperOptions(bodyOrOptions)) {
      body = bodyOrOptions
    } else if (bodyOrOptions && this.isHelperOptions(bodyOrOptions)) {
      opts = bodyOrOptions
      body = undefined
    } else if (bodyOrOptions && options) {
      body = bodyOrOptions
      opts = options
    }

    return this.request("DELETE", path, body, opts)
  }

  private isHelperOptions(obj: any): obj is HelperOptions {
    return (
      obj &&
      (typeof obj.headers === "object" || typeof obj.responseType === "string")
    )
  }

  async download(
    path: string,
    body?: any,
  ): Promise<{
    blob: Blob
    filename: string | null
    contentType: string | null
  }> {
    let fullPath = withApiPrefix(path)
    if (fullPath.endsWith("?")) {
      fullPath = fullPath.slice(0, -1)
    }

    const initMethod = body ? "POST" : "GET"
    await ensureInitialized(initMethod, fullPath)

    try {
      const response = await callPythonFunction<PythonResponse>(
        "controller",
        "handle",
        body ? "POST" : "GET",
        fullPath,
        body,
        {},
      )
      const data = responseBody(response)

      if (response.status >= 400) {
        const error: any = new Error(data?.message || "Download failed")
        error.status = response.status
        throw error
      }

      // Convert response.data to Blob
      // Python bytes through Pyodide can come as:
      // - Uint8Array (ideal)
      // - ArrayBuffer
      // - Object with numeric keys like {0: 110, 1: 97, ...} (common case)
      // - String
      let blob: Blob
      if (data instanceof Uint8Array) {
        blob = new Blob([data as BlobPart])
      } else if (data instanceof ArrayBuffer) {
        blob = new Blob([data])
      } else if (typeof data === "string") {
        blob = new Blob([data], { type: "text/plain;charset=utf-8" })
      } else if (
        typeof response.json !== "string" &&
        data &&
        typeof data === "object" &&
        "0" in data
      ) {
        // Pyodide converts Python bytes to an object with numeric keys {0: val, 1: val, ...}
        // Find the length by checking for the highest numeric key
        const keys = Object.keys(data)
          .filter(k => /^\d+$/.test(k))
          .map(Number)
        const maxIndex = Math.max(...keys)
        const uint8Array = new Uint8Array(maxIndex + 1)
        for (let i = 0; i <= maxIndex; i++) {
          uint8Array[i] = data[i] ?? 0
        }
        blob = new Blob([uint8Array as BlobPart])
      } else {
        blob = new Blob([response.json ?? JSON.stringify(data)], {
          type: "application/json",
        })
      }

      // Headers are in response.headers
      // Need to handle case-insensitivity if python returns specific case
      const headers = response.headers
      // Helper to get header case-insensitively
      const getHeader = (key: string) => {
        const k = key.toLowerCase()
        for (const h in headers) {
          if (h.toLowerCase() === k) return headers[h]
        }
        return null
      }

      const dispositionHeader = getHeader("Content-Disposition")
      let filename: string | null = null

      if (dispositionHeader) {
        // Same extraction logic
        const utfMatch = dispositionHeader.match(/filename\*=UTF-8''([^;]+)/i)
        if (utfMatch?.[1]) {
          try {
            filename = decodeURIComponent(utfMatch[1])
          } catch {
            filename = utfMatch[1]
          }
          filename = filename.replace(/^"|"$/g, "")
        } else {
          const fallbackMatch = dispositionHeader.match(
            /filename="?([^";]+)"?/i,
          )
          if (fallbackMatch?.[1]) {
            filename = fallbackMatch[1]
          }
        }
      }

      return {
        blob,
        filename,
        contentType: getHeader("Content-Type") || null,
      }
    } catch (e: any) {
      appConsole.error(`Pyodide Download Error [${path}]:`, e)
      throw new Error(typeof e === "string" ? e : e.message, { cause: e })
    }
  }

  async getImageUrl(path: string, cacheKey?: string | number): Promise<string> {
    if (path.startsWith("/static/")) {
      const filePath = path.replace("/static/", "")
      const cleanPath = filePath.split("?")[0]
      try {
        const uri = await jsBridge.filesystem.getFileUri(cleanPath)
        if (cacheKey !== undefined && cacheKey !== null) {
          return `${uri}${uri.includes("?") ? "&" : "?"}v=${encodeURIComponent(String(cacheKey))}`
        }
        return uri
      } catch (e) {
        logDebug(`Failed to get file URI for ${cleanPath}:`, e)
        return ""
      }
    }

    const cacheSuffix =
      cacheKey === undefined || cacheKey === null
        ? ""
        : `${path.includes("?") ? "&" : "?"}v=${encodeURIComponent(
            String(cacheKey),
          )}`
    const { blob } = await this.download(`${path}${cacheSuffix}`)
    return URL.createObjectURL(blob)
  }

  private async request<T>(
    method: string,
    path: string,
    body?: any,
    options?: HelperOptions,
  ): Promise<T> {
    logInfo(`${method} ${path}`)

    let fullPath = withApiPrefix(path)
    if (fullPath.endsWith("?")) {
      fullPath = fullPath.slice(0, -1)
    }
    logDebug(`Full API path: ${fullPath}`)

    await ensureInitialized(method, fullPath)

    let payload = body
    let headers: Record<string, string> = { ...(options?.headers || {}) }
    if (body instanceof FormData) {
      headers = { "Content-Type": "multipart/form-data", ...headers }
      const formDataPayload: Record<string, any> = {}
      for (const [key, value] of (body as any).entries()) {
        if (value instanceof Blob) {
          const buffer = await value.arrayBuffer()
          formDataPayload[key] = {
            _type: "file",
            name: (value as File).name || "blob",
            type: value.type,
            content: new Uint8Array(buffer),
          }
        } else {
          formDataPayload[key] = value
        }
      }
      payload = formDataPayload
    }

    try {
      const response = await callPythonFunction<PythonResponse>(
        "controller",
        "handle",
        method,
        fullPath,
        payload,
        headers,
      )
      const data = responseBody(response)

      logDebug(`${path} Response status: ${response.status}`)

      if (response.status >= 400) {
        const error: any = new Error(data?.message || "Request failed")
        error.status = response.status
        error.code = data?.code
        error.details = data?.details
        error.data = data
        throw error
      }

      if (response.status === 204) {
        return null as unknown as T
      }

      return data as T
    } catch (e: any) {
      appConsole.error(`[PyodideApiClient] ${method} ${path}:`, e)

      if (typeof e === "string") {
        throw new Error(e, { cause: e })
      }
      throw e
    }
  }
}
