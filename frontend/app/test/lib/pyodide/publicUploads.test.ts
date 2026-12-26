import { beforeEach, describe, expect, it, vi } from "vitest"

const phone = vi.hoisted(() => ({
  platform: "android",
  publicStorage: "granted",
  // "DIRECTORY/path" -> content
  files: new Map<string, string>(),
  directories: new Set<string>(),
  // Left by a previous installation: the name is taken but cannot be opened
  foreign: new Set<string>(),
  calls: [] as string[],
}))

const filesystem = vi.hoisted(() => {
  const at = (directory: string, path: string) =>
    `${directory}/${path}`.replace(/\/$/, "")
  const parentOf = (key: string) => key.slice(0, key.lastIndexOf("/"))
  const childrenOf = (key: string) =>
    [...phone.files.keys(), ...phone.directories].filter(
      child => parentOf(child) === key,
    )
  const foreignIn = (key: string) =>
    [...phone.foreign].some(child => child.startsWith(`${key}/`))
  const addDirectory = (key: string) => {
    for (let dir = key; dir.includes("/"); dir = parentOf(dir)) {
      phone.directories.add(dir)
    }
  }
  const put = (key: string, data: string) => {
    if (phone.foreign.has(key)) throw new Error("EACCES")
    phone.files.set(key, data)
  }
  const take = (key: string) => {
    const data = phone.files.get(key)
    if (data === undefined) throw new Error(`Does not exist: ${key}`)
    return data
  }

  type Single = { path: string; directory: string }
  type Double = {
    from: string
    to: string
    directory: string
    toDirectory: string
  }

  return {
    implementations: {
      checkPermissions: async () => ({ publicStorage: phone.publicStorage }),
      stat: async ({ path, directory }: Single) => {
        const key = at(directory, path)
        if (phone.directories.has(key)) return { type: "directory" }
        take(key)
        return { type: "file" }
      },
      readFile: async ({ path, directory }: Single) => ({
        data: take(at(directory, path)),
      }),
      writeFile: async ({
        path,
        directory,
        data,
      }: Single & { data: string }) => {
        const key = at(directory, path)
        put(key, data)
        addDirectory(parentOf(key))
      },
      deleteFile: async ({ path, directory }: Single) => {
        const key = at(directory, path)
        take(key)
        phone.files.delete(key)
      },
      mkdir: async ({ path, directory }: Single) => {
        addDirectory(at(directory, path))
      },
      readdir: async ({ path, directory }: Single) => {
        const key = at(directory, path)
        if (!phone.directories.has(key)) throw new Error("Does not exist")
        return {
          files: childrenOf(key).map(child => ({
            name: child.slice(key.length + 1),
            type: phone.files.has(child) ? "file" : "directory",
          })),
        }
      },
      rmdir: async ({
        path,
        directory,
        recursive,
      }: Single & { recursive: boolean }) => {
        const key = at(directory, path)
        if (!phone.directories.has(key)) throw new Error("Does not exist")
        if (!recursive && childrenOf(key).length) throw new Error("Not empty")
        for (const child of [...phone.files.keys(), ...phone.directories]) {
          if (child.startsWith(`${key}/`)) {
            phone.files.delete(child)
            if (!foreignIn(child)) phone.directories.delete(child)
          }
        }
        if (foreignIn(key)) throw new Error("ENOTEMPTY")
        phone.directories.delete(key)
      },
      copy: async ({ from, to, directory, toDirectory }: Double) => {
        const target = at(toDirectory, to)
        const data = take(at(directory, from))
        if (!phone.directories.has(parentOf(target))) throw new Error("ENOENT")
        put(target, data)
      },
      rename: async ({ from, to, directory, toDirectory }: Double) => {
        const target = at(toDirectory, to)
        const data = take(at(directory, from))
        if (!phone.directories.has(parentOf(target))) throw new Error("ENOENT")
        put(target, data)
        phone.files.delete(at(directory, from))
      },
      getUri: async ({ path, directory }: Single) => ({
        uri: `file:///${at(directory, path)}`,
      }),
    } as Record<string, (options: any) => Promise<any>>,
  }
})

const Filesystem = vi.hoisted(
  () => ({}) as Record<string, ReturnType<typeof vi.fn>>,
)

vi.mock("@capacitor/core", () => ({
  Capacitor: {
    convertFileSrc: (uri: string) => uri,
    getPlatform: () => phone.platform,
  },
}))

vi.mock("@capacitor/filesystem", () => ({
  Directory: { Documents: "DOCUMENTS", Data: "DATA", Cache: "CACHE" },
  Encoding: { UTF8: "utf8" },
  Filesystem,
}))

vi.mock("@/lib/capacitor/appConsole", () => ({
  appConsole: { warn: vi.fn() },
}))

import {
  clearPublicUploads,
  filesystemBridge,
} from "@/lib/pyodide/bridges/filesystemBridge"

const PUBLIC = "DOCUMENTS/finanze_uploads"
const PRIVATE = "DATA/finanze_uploads"
const CACHE = "CACHE/finanze_uploads"

function givenPublic(path: string, content: string) {
  const key = `${PUBLIC}/${path}`
  phone.files.set(key, content)
  for (let dir = key; dir.includes("/");) {
    dir = dir.slice(0, dir.lastIndexOf("/"))
    phone.directories.add(dir)
  }
}

function filesNow() {
  return Object.fromEntries([...phone.files.entries()].sort())
}

function failOnce(method: string, error = new Error("EIO")) {
  Filesystem[method].mockImplementationOnce(async () => {
    throw error
  })
}

beforeEach(() => {
  phone.platform = "android"
  phone.publicStorage = "granted"
  phone.files.clear()
  phone.directories.clear()
  phone.foreign.clear()
  phone.calls.length = 0
  for (const [name, implementation] of Object.entries(
    filesystem.implementations,
  )) {
    Filesystem[name] = vi.fn(async options => {
      phone.calls.push(`${name} ${options?.directory ?? ""}`.trim())
      return implementation(options)
    })
  }
})

describe("datasets on Android", () => {
  it("are saved and read in the app's cache", async () => {
    await filesystemBridge.createDirectory("datasets/fx")
    await filesystemBridge.writeFile("datasets/fx/EUR.json", "{}", false)
    await filesystemBridge.createDirectory("crypto_cache")
    await filesystemBridge.writeFile("crypto_cache/coins.json", "[]", false)

    expect(filesNow()).toEqual({
      [`${CACHE}/crypto_cache/coins.json`]: "[]",
      [`${CACHE}/datasets/fx/EUR.json`]: "{}",
    })
    expect(await filesystemBridge.fileExists("datasets/fx/EUR.json")).toBe(true)
    expect(await filesystemBridge.readFile("datasets/fx/EUR.json", false)).toBe(
      "{}",
    )
    expect(phone.calls.some(call => call.includes("DOCUMENTS"))).toBe(false)
  })

  it("are saved although a previous installation left its own", async () => {
    givenPublic("crypto_cache/.keep", "")
    phone.foreign.add(`${PUBLIC}/crypto_cache/coins.json`)

    await filesystemBridge.createDirectory("crypto_cache")
    await filesystemBridge.writeFile("crypto_cache/coins.json", "[]", false)
    await clearPublicUploads()

    expect(
      await filesystemBridge.readFile("crypto_cache/coins.json", false),
    ).toBe("[]")
    expect(phone.foreign.size).toBe(1)
  })

  it("lose the old public copies and the empty folder", async () => {
    givenPublic("crypto_cache/coins.json", "[]")
    givenPublic("datasets/fx/EUR.json", "{}")

    await clearPublicUploads()

    expect(filesNow()).toEqual({})
    expect(phone.directories.has(PUBLIC)).toBe(false)
  })

  it("keep working when the public copies cannot be deleted", async () => {
    givenPublic("crypto_cache/coins.json", "old")
    givenPublic("real_estate/a.jpg", "house")
    failOnce("rmdir")

    await expect(clearPublicUploads()).resolves.toBeUndefined()

    expect(await filesystemBridge.fileExists("crypto_cache/coins.json")).toBe(
      false,
    )
    expect(phone.files.get(`${PRIVATE}/real_estate/a.jpg`)).toBe("house")
  })
})

describe("real estate photos on Android", () => {
  const photo = "real_estate/a.jpg"

  it("are copied on one start and deleted from the public folder on the next", async () => {
    givenPublic(photo, "house")
    givenPublic("real_estate/b.png", "flat")
    expect(await filesystemBridge.getFileUri(photo)).toBe(
      `file:///${PUBLIC}/${photo}`,
    )

    await clearPublicUploads()

    expect(filesNow()).toEqual({
      [`${PRIVATE}/${photo}`]: "house",
      [`${PRIVATE}/real_estate/b.png`]: "flat",
      [`${PUBLIC}/${photo}`]: "house",
      [`${PUBLIC}/real_estate/b.png`]: "flat",
    })
    expect(await filesystemBridge.getFileUri(photo)).toBe(
      `file:///${PRIVATE}/${photo}`,
    )

    await clearPublicUploads()

    const moved = {
      [`${PRIVATE}/${photo}`]: "house",
      [`${PRIVATE}/real_estate/b.png`]: "flat",
    }
    expect(filesNow()).toEqual(moved)
    expect(phone.directories.has(PUBLIC)).toBe(false)

    await clearPublicUploads()

    expect(filesNow()).toEqual(moved)
    expect(await filesystemBridge.getFileUri(photo)).toBe(
      `file:///${PRIVATE}/${photo}`,
    )
  })

  it.each([
    ["copying", "copy"],
    ["checking the copy", "readFile"],
    ["placing the copy", "rename"],
  ])("survive a cut while %s", async (_step, method) => {
    givenPublic(photo, "house")
    Filesystem[method].mockImplementationOnce(async () => {
      if (method === "copy") phone.files.set(`${CACHE}/${photo}`, "hou")
      throw new Error("cut")
    })

    await clearPublicUploads()

    expect(phone.files.get(`${PUBLIC}/${photo}`)).toBe("house")
    expect(phone.files.has(`${PRIVATE}/${photo}`)).toBe(false)
    expect(await filesystemBridge.getFileUri(photo)).toBe(
      `file:///${PUBLIC}/${photo}`,
    )

    await clearPublicUploads()
    await clearPublicUploads()

    expect(filesNow()).toEqual({ [`${PRIVATE}/${photo}`]: "house" })
  })

  it("survive a cut while deleting the original", async () => {
    givenPublic(photo, "house")
    await clearPublicUploads()
    failOnce("deleteFile")

    await clearPublicUploads()
    expect(phone.files.get(`${PRIVATE}/${photo}`)).toBe("house")

    await clearPublicUploads()
    expect(filesNow()).toEqual({ [`${PRIVATE}/${photo}`]: "house" })
  })

  it("are not replaced by a copy that does not match", async () => {
    givenPublic(photo, "house")
    Filesystem.copy.mockImplementationOnce(async () => {
      phone.files.set(`${CACHE}/${photo}`, "hou")
    })

    await clearPublicUploads()

    expect(phone.files.has(`${PRIVATE}/${photo}`)).toBe(false)
    expect(phone.files.get(`${PUBLIC}/${photo}`)).toBe("house")
  })

  it("keep the original when the private copy got damaged", async () => {
    givenPublic(photo, "house")
    await clearPublicUploads()
    phone.files.set(`${PRIVATE}/${photo}`, "")

    await clearPublicUploads()

    expect(phone.files.get(`${PUBLIC}/${photo}`)).toBe("house")
  })

  it("stay where they are when they cannot be read, without stopping the rest", async () => {
    givenPublic("real_estate/locked.jpg", "secret")
    givenPublic(photo, "house")
    const { copy } = filesystem.implementations
    Filesystem.copy.mockImplementation(async options => {
      if (options.from.endsWith("locked.jpg")) throw new Error("EACCES")
      return copy(options)
    })

    await clearPublicUploads()
    await clearPublicUploads()

    expect(filesNow()).toEqual({
      [`${PRIVATE}/${photo}`]: "house",
      [`${PUBLIC}/real_estate/locked.jpg`]: "secret",
    })
    expect(await filesystemBridge.getFileUri("real_estate/locked.jpg")).toBe(
      `file:///${PUBLIC}/real_estate/locked.jpg`,
    )
  })

  it("leave the ones in the gallery's bin alone", async () => {
    givenPublic("real_estate/.trashed-1767000000-a.jpg", "house")

    await clearPublicUploads()
    await clearPublicUploads()

    expect(filesNow()).toEqual({
      [`${PUBLIC}/real_estate/.trashed-1767000000-a.jpg`]: "house",
    })
  })

  it("are saved in the private folder and replace the public one", async () => {
    givenPublic(photo, "old")

    await filesystemBridge.createDirectory("real_estate")
    await filesystemBridge.writeFile(photo, "new", true)

    expect(filesNow()).toEqual({ [`${PRIVATE}/${photo}`]: "new" })
  })

  it("are replaced although the public one belongs to a previous installation", async () => {
    phone.foreign.add(`${PUBLIC}/${photo}`)

    await filesystemBridge.createDirectory("real_estate")
    await filesystemBridge.writeFile(photo, "new", true)

    expect(await filesystemBridge.getFileUri(photo)).toBe(
      `file:///${PRIVATE}/${photo}`,
    )
  })

  it("never go back to an old public one that could not be deleted", async () => {
    givenPublic(photo, "old")
    failOnce("deleteFile")

    await filesystemBridge.writeFile(photo, "new", true)
    await clearPublicUploads()
    await clearPublicUploads()

    expect(phone.files.get(`${PRIVATE}/${photo}`)).toBe("new")
  })

  it("keep the new one when it is replaced while being moved", async () => {
    givenPublic(photo, "old")
    const { rename } = filesystem.implementations
    let replaced: Promise<void> | undefined
    Filesystem.rename.mockImplementationOnce(async options => {
      replaced = filesystemBridge.writeFile(photo, "new", true)
      await new Promise(resolve => setTimeout(resolve, 0))
      return rename(options)
    })

    await clearPublicUploads()
    await replaced

    expect(filesNow()).toEqual({ [`${PRIVATE}/${photo}`]: "new" })
  })

  it("are deleted from both folders", async () => {
    givenPublic(photo, "house")
    await clearPublicUploads()

    expect(await filesystemBridge.deleteFile(photo)).toBe(true)
    expect(filesNow()).toEqual({})
    expect(await filesystemBridge.deleteFile(photo)).toBe(false)
  })
})

describe("without access to the public folder", () => {
  it("never opens it on Android 10 and older", async () => {
    phone.publicStorage = "denied"

    await filesystemBridge.createDirectory("real_estate")
    await filesystemBridge.writeFile("real_estate/a.jpg", "house", true)
    await filesystemBridge.getFileUri("real_estate/missing.jpg")
    await filesystemBridge.deleteFile("real_estate/a.jpg")
    await clearPublicUploads()

    expect(phone.calls.some(call => call.includes("DOCUMENTS"))).toBe(false)
  })
})

describe("on iOS", () => {
  it("keeps using Documents, which is the same folder as Data there", async () => {
    phone.platform = "ios"
    givenPublic("real_estate/a.jpg", "house")
    givenPublic("crypto_cache/coins.json", "[]")

    await clearPublicUploads()
    expect(phone.calls).toEqual([])

    await filesystemBridge.writeFile("real_estate/a.jpg", "new house", true)
    await filesystemBridge.writeFile("datasets/EUR.json", "{}", false)

    expect(filesNow()).toEqual({
      [`${PUBLIC}/crypto_cache/coins.json`]: "[]",
      [`${PUBLIC}/datasets/EUR.json`]: "{}",
      [`${PUBLIC}/real_estate/a.jpg`]: "new house",
    })
    expect(await filesystemBridge.getFileUri("real_estate/a.jpg")).toBe(
      `file:///${PUBLIC}/real_estate/a.jpg`,
    )
  })
})
