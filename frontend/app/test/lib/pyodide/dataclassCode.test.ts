// @vitest-environment node
import fs from "node:fs"
import { createRequire } from "node:module"
import os from "node:os"
import path from "node:path"
import { afterEach, beforeEach, describe, expect, it } from "vitest"
// @ts-expect-error plain Node script, without types
import { saveDataclassCode } from "../../../scripts/save-dataclass-code.mjs"

const PYODIDE_ROOT = path.dirname(
  createRequire(import.meta.url).resolve("pyodide"),
)
const LOADER = path.resolve(__dirname, "../../../src/python/dataclass_code.py")

const dataclass = (name: string, field: string) =>
  `from dataclasses import dataclass\n\n\n@dataclass\nclass ${name}:\n    ${field}: int\n`

const STAGES = ["CORE", "DEFERRED", "LAZY", "BACKGROUND"]

let root: string
let bundles: Record<string, string[]>

function addModule(bundle: string, name: string, source: string) {
  fs.writeFileSync(path.join(root, name), source)
  bundles[bundle].push(name)
}

function save(): Promise<Record<string, string[]>> {
  return saveDataclassCode({
    destRoot: root,
    pyodideRoot: PYODIDE_ROOT,
    bundles,
  })
}

beforeEach(() => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), "finanze-dataclass-"))
  bundles = {
    core: [],
    core_shared: [],
    deferred: [],
    deferred_shared: [],
    lazy: [],
    lazy_shared: [],
    background: [],
  }
  addModule("core_shared", "dataclass_code.py", fs.readFileSync(LOADER, "utf8"))
  addModule(
    "core_shared",
    "wheels_manifest.py",
    STAGES.map(
      stage => `PYODIDE_PACKAGES_${stage} = []\nLOCAL_WHEELS_${stage} = []\n`,
    ).join(""),
  )
  addModule(
    "core",
    "init.py",
    [
      "async def initialize(*_):",
      "    import js",
      "    assert not await js.jsBridge.preferences.get('any')",
      "async def initialize_deferred():",
      "    import both, main_only",
      "async def initialize_lazy():",
      "    pass",
    ].join("\n"),
  )
  addModule(
    "background",
    "init_background.py",
    "async def initialize(*_):\n    import both, background_only\n",
  )
  addModule("deferred_shared", "both.py", dataclass("Both", "a"))
  addModule("deferred", "main_only.py", dataclass("MainOnly", "b"))
  addModule("background", "background_only.py", dataclass("Only", "c"))
})

afterEach(() => fs.rmSync(root, { recursive: true, force: true }))

describe("saved dataclass code", { timeout: 60_000 }, () => {
  it("goes in the bundles of the workers that use it", async () => {
    const saved = await save()

    const added = Object.entries(saved).flatMap(([bundle, files]) =>
      files.filter(file => !bundles[bundle].includes(file)),
    )
    expect(added.sort()).toEqual([
      "dataclass_code_background.bin",
      "dataclass_code_deferred.bin",
      "dataclass_code_deferred_shared.bin",
    ])
    for (const file of added) {
      expect(fs.statSync(path.join(root, file)).size).toBeGreaterThan(0)
    }
  })

  it("fails the build when a class changes in every start", async () => {
    addModule(
      "deferred_shared",
      "both.py",
      "import uuid\nfrom dataclasses import make_dataclass\n\nBoth = make_dataclass('Both', ['a' + uuid.uuid4().hex])\n",
    )

    await expect(save()).rejects.toThrow(
      /main worker still compiles the code of 1 dataclasses/,
    )
  })

  it("fails the build when dataclasses no longer runs its code with exec", async () => {
    addModule("deferred_shared", "both.py", "")
    addModule("deferred", "main_only.py", "")

    await expect(save()).rejects.toThrow(/no longer runs the code/)
  })

  it("fails the build with the output of a backend that does not start", async () => {
    addModule(
      "deferred",
      "main_only.py",
      "print('about to fail')\nimport missing_module\n",
    )

    await expect(save()).rejects.toThrow(
      /main worker[^]*missing_module[^]*about to fail/,
    )
  })
})
