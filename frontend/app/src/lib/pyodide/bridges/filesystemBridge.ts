import { Capacitor } from "@capacitor/core"
import { Filesystem, Directory, Encoding } from "@capacitor/filesystem"
import { appConsole } from "@/lib/capacitor/appConsole"

const UPLOADS_DIR = "finanze_uploads"
const DATASET_DIRS = ["crypto_cache", "datasets"]
const PHOTOS_DIR = "real_estate"

function isNativeMobile(): boolean {
  const platform = Capacitor.getPlatform()
  return platform === "ios" || platform === "android"
}

function isAndroid(): boolean {
  return Capacitor.getPlatform() === "android"
}

function isDataset(path: string): boolean {
  return DATASET_DIRS.includes(path.split("/")[0])
}

/**
 * Only Android's Documents folder is public. Datasets go to the cache, which is
 * left out of Android's backup: over 25 MB nothing is saved, database included.
 */
function directoryFor(path: string): Directory {
  if (!isAndroid()) return Directory.Documents
  return isDataset(path) ? Directory.Cache : Directory.Data
}

/** False on Android 10 and older, where the app never could use that folder. */
async function canUsePublicFolder(): Promise<boolean> {
  if (!isAndroid()) return false
  const { publicStorage } = await Filesystem.checkPermissions()
  return publicStorage === "granted"
}

let lastChange: Promise<unknown> = Promise.resolve()

/** One change at a time, so moving a photo never overwrites a newer one. */
function exclusive<T>(change: () => Promise<T>): Promise<T> {
  const result = lastChange.then(change)
  lastChange = result.catch(() => undefined)
  return result
}

async function exists(path: string, directory: Directory): Promise<boolean> {
  try {
    await Filesystem.stat({ path: `${UPLOADS_DIR}/${path}`, directory })
    return true
  } catch {
    return false
  }
}

async function remove(path: string, directory: Directory): Promise<boolean> {
  try {
    await Filesystem.deleteFile({ path: `${UPLOADS_DIR}/${path}`, directory })
    return true
  } catch {
    return false
  }
}

async function removePublicCopy(path: string): Promise<boolean> {
  if (isDataset(path) || !(await canUsePublicFolder())) return false
  return remove(path, Directory.Documents)
}

/** Photos not moved yet are still served from the public folder. */
async function locate(path: string): Promise<Directory> {
  const directory = directoryFor(path)
  if (!isAndroid() || isDataset(path) || (await exists(path, directory))) {
    return directory
  }
  const isPublic =
    (await canUsePublicFolder()) && (await exists(path, Directory.Documents))
  return isPublic ? Directory.Documents : directory
}

async function writeFile(
  path: string,
  data: string,
  isBase64: boolean,
): Promise<void> {
  await exclusive(async () => {
    await Filesystem.writeFile({
      path: `${UPLOADS_DIR}/${path}`,
      data,
      directory: directoryFor(path),
      ...(isBase64 ? {} : { encoding: Encoding.UTF8 }),
      recursive: true,
    })
    await removePublicCopy(path)
  })
}

async function readFile(path: string, asBase64: boolean): Promise<string> {
  const fullPath = `${UPLOADS_DIR}/${path}`
  const directory = await locate(path)

  if (asBase64) {
    const result = await Filesystem.readFile({
      path: fullPath,
      directory,
    })
    if (typeof result.data === "string") {
      return result.data
    }
    if (result.data instanceof Blob) {
      const buffer = await result.data.arrayBuffer()
      const bytes = new Uint8Array(buffer)
      let binary = ""
      for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i])
      }
      return btoa(binary)
    }
    return ""
  } else {
    const result = await Filesystem.readFile({
      path: fullPath,
      directory,
      encoding: Encoding.UTF8,
    })
    return result.data as string
  }
}

async function deleteFile(path: string): Promise<boolean> {
  return exclusive(async () => {
    const publicRemoved = await removePublicCopy(path)
    const removed = await remove(path, directoryFor(path))
    return removed || publicRemoved
  })
}

async function fileExists(path: string): Promise<boolean> {
  return exists(path, await locate(path))
}

async function directoryExists(
  path: string,
  directory: Directory,
): Promise<boolean> {
  try {
    const fullPath = `${UPLOADS_DIR}/${path}`
    const result = await Filesystem.stat({
      path: fullPath,
      directory,
    })
    return result.type === "directory"
  } catch {
    return false
  }
}

async function getFileUri(path: string): Promise<string> {
  const fullPath = `${UPLOADS_DIR}/${path}`
  const directory = await locate(path)

  if (!isNativeMobile()) {
    const result = await Filesystem.readFile({
      path: fullPath,
      directory,
    })
    const data = result.data as string
    return `data:application/octet-stream;base64,${data}`
  }

  const result = await Filesystem.getUri({
    path: fullPath,
    directory,
  })
  return Capacitor.convertFileSrc(result.uri)
}

async function ensureDirectory(
  path: string,
  directory: Directory,
): Promise<void> {
  const fullPath = `${UPLOADS_DIR}/${path}`
  if (await directoryExists(path, directory)) {
    return
  }

  try {
    await Filesystem.mkdir({
      path: fullPath,
      directory,
      recursive: true,
    })
  } catch (error) {
    if (await directoryExists(path, directory)) {
      return
    }
    throw error
  }
}

async function createDirectory(path: string): Promise<void> {
  await ensureDirectory(path, directoryFor(path))
}

async function haveSameContent(
  path: string,
  first: Directory,
  second: Directory,
): Promise<boolean> {
  const fullPath = `${UPLOADS_DIR}/${path}`
  const a = await Filesystem.readFile({ path: fullPath, directory: first })
  const b = await Filesystem.readFile({ path: fullPath, directory: second })
  return a.data === b.data
}

/**
 * Takes two starts: the first one copies the photo and the next one deletes the
 * original, so a phone that dies before the copy reaches the disk loses nothing.
 * The copy is checked in the cache before taking its final place.
 */
async function movePhoto(path: string): Promise<void> {
  const fullPath = `${UPLOADS_DIR}/${path}`

  if (await exists(path, Directory.Data)) {
    if (await haveSameContent(path, Directory.Documents, Directory.Data)) {
      await remove(path, Directory.Documents)
    }
    return
  }

  await ensureDirectory(PHOTOS_DIR, Directory.Cache)
  await ensureDirectory(PHOTOS_DIR, Directory.Data)
  await Filesystem.copy({
    from: fullPath,
    directory: Directory.Documents,
    to: fullPath,
    toDirectory: Directory.Cache,
  })
  if (!(await haveSameContent(path, Directory.Documents, Directory.Cache))) {
    throw new Error("The copy does not match the original")
  }
  await Filesystem.rename({
    from: fullPath,
    directory: Directory.Cache,
    to: fullPath,
    toDirectory: Directory.Data,
  })
}

async function removePublicFolder(
  path: string,
  recursive: boolean,
): Promise<void> {
  try {
    await Filesystem.rmdir({ path, directory: Directory.Documents, recursive })
  } catch {
    // Missing, not empty or left by a previous installation
  }
}

export async function clearPublicUploads(): Promise<void> {
  try {
    if (
      !(await canUsePublicFolder()) ||
      !(await directoryExists("", Directory.Documents))
    ) {
      return
    }

    for (const datasetDir of DATASET_DIRS) {
      await removePublicFolder(`${UPLOADS_DIR}/${datasetDir}`, true)
    }

    if (await directoryExists(PHOTOS_DIR, Directory.Documents)) {
      const { files } = await Filesystem.readdir({
        path: `${UPLOADS_DIR}/${PHOTOS_DIR}`,
        directory: Directory.Documents,
      })
      // The gallery's bin renames files to ".trashed-…"
      const photos = files.filter(
        ({ name, type }) => type === "file" && !name.startsWith("."),
      )
      for (const { name } of photos) {
        try {
          await exclusive(() => movePhoto(`${PHOTOS_DIR}/${name}`))
        } catch (error) {
          appConsole.warn("[Filesystem] Photo left where it was:", error)
        }
      }
      await removePublicFolder(`${UPLOADS_DIR}/${PHOTOS_DIR}`, false)
    }
    await removePublicFolder(UPLOADS_DIR, false)
  } catch (error) {
    appConsole.warn("[Filesystem] Could not clear the public folder:", error)
  }
}

export const filesystemBridge = {
  writeFile,
  readFile,
  deleteFile,
  fileExists,
  getFileUri,
  createDirectory,
}
