// @vitest-environment node
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { loadPyodide, type PyodideInterface } from "pyodide"
import { afterAll, beforeAll, describe, expect, it } from "vitest"
// @ts-expect-error plain Node script, without types
import * as precompile from "../../../scripts/precompile-python.mjs"
import { readModuleBundle } from "@/lib/pyodide/worker/moduleBundle"

function toArrayBuffer(buffer: Buffer): ArrayBuffer {
  return new Uint8Array(buffer).buffer
}

const encode = (text: string) => Buffer.from(text, "utf8")
const decode = (data: Uint8Array) => new TextDecoder().decode(data)

describe("module bundles", () => {
  it("reads back the packed files, empty and binary ones included", () => {
    const binary = Buffer.from([0, 255, 10, 13, 0])
    const files = readModuleBundle(
      toArrayBuffer(
        precompile.packBundle([
          { name: "a/__init__.py", data: Buffer.alloc(0) },
          { name: "a/ñandú.py", data: encode("x = '€'") },
          { name: "b.bin", data: binary },
        ]),
      ),
    )

    expect(files.map(file => file.path)).toEqual([
      "a/__init__.py",
      "a/ñandú.py",
      "b.bin",
    ])
    expect(files[0].data).toHaveLength(0)
    expect(decode(files[1].data)).toBe("x = '€'")
    expect([...files[2].data]).toEqual([...binary])
  })

  it("rejects a truncated bundle", () => {
    const bundle = precompile.packBundle([
      { name: "a.py", data: encode("x = 1") },
    ])

    expect(() =>
      readModuleBundle(toArrayBuffer(bundle.subarray(0, bundle.length - 1))),
    ).toThrow(/expected/)
  })
})

describe("precompiled modules", () => {
  let root: string
  let pyodide: PyodideInterface

  beforeAll(async () => {
    root = fs.mkdtempSync(path.join(os.tmpdir(), "finanze-bundle-"))
    fs.mkdirSync(path.join(root, "pkg"))
    fs.writeFileSync(path.join(root, "pkg/__init__.py"), "")
    fs.writeFileSync(
      path.join(root, "pkg/mod.py"),
      "VALUE = 41 + 1\n\n\ndef fail():\n    raise ValueError(VALUE)\n",
    )
    await precompile.writeModuleBundles({
      destRoot: root,
      pyodideRoot: path.join(root, "no-pyodide"),
      wheelsRoot: path.join(root, "no-wheels"),
      bundles: { core: ["pkg/__init__.py", "pkg/mod.py"] },
      precompile: true,
    })
    pyodide = await loadPyodide()
    const bundle = fs.readFileSync(path.join(root, "bundle_core.bin"))
    for (const { path: file, data } of readModuleBundle(
      toArrayBuffer(bundle),
    )) {
      const target = `/python/${file}`
      pyodide.FS.mkdirTree(path.posix.dirname(target))
      pyodide.FS.writeFile(target, data)
    }
    pyodide.runPython('import sys; sys.path.insert(0, "/python")')
  }, 60_000)

  afterAll(() => fs.rmSync(root, { recursive: true, force: true }))

  it("runs the shipped bytecode without compiling the source", () => {
    const compiled = pyodide.runPython(`
import importlib._bootstrap_external as external
compiled = []
original = external.SourceLoader.source_to_code
def spy(self, data, path, **kwargs):
    compiled.append(path)
    return original(self, data, path, **kwargs)
external.SourceLoader.source_to_code = spy
try:
    import pkg.mod
finally:
    external.SourceLoader.source_to_code = original
compiled.extend([pkg.mod.VALUE, pkg.mod.__cached__])
compiled
`)
    expect(compiled.toJs()).toEqual([
      42,
      "/python/pkg/__pycache__/mod.cpython-314.pyc",
    ])
  })

  it("keeps the source lines in the tracebacks", () => {
    const text = pyodide.runPython(`
import traceback
from pkg.mod import fail
try:
    fail()
except ValueError:
    text = traceback.format_exc()
text
`)
    expect(text).toContain('File "/python/pkg/mod.py", line 5, in fail')
    expect(text).toContain("raise ValueError(VALUE)")
  })
})
