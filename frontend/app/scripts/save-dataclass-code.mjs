import fs from "fs"
import path from "path"
import { loadPyodide } from "pyodide"

const STAGE_BUNDLES = JSON.parse(
  fs.readFileSync(
    new URL("../src/lib/pyodide/worker/stageBundles.json", import.meta.url),
    "utf8",
  ),
)

// How src/lib/pyodide/init.ts starts each stage
const WORKERS = {
  main: {
    core: "import init; await init.initialize('android', '16')",
    deferred: "await init.initialize_deferred()",
    lazy: "await init.initialize_lazy()",
  },
  background: {
    background:
      "import init_background; await init_background.initialize('android', '16')",
  },
}

const ENTER_STAGE = `
import importlib
import sys

for path in ("/python", "/python/finanze"):
    if path not in sys.path:
        sys.path.insert(0, path)
importlib.invalidate_caches()

import dataclass_code
import wheels_manifest

dataclass_code.load_saved(loaded_bundles.to_py())
[
    *getattr(wheels_manifest, f"PYODIDE_PACKAGES_{stage.upper()}"),
    *getattr(wheels_manifest, f"LOCAL_WHEELS_{stage.upper()}"),
]
`

const RECORD = `
import builtins
import dataclasses
import marshal

import dataclass_code

recorded = {}


def record(source, globals_, locals_):
    code = compile(source, "<string>", "exec", dont_inherit=True)
    recorded[dataclass_code.digest(source).hex()] = marshal.dumps(code)
    builtins.exec(code, globals_, locals_)


dataclasses.exec = record
`

const PACK = `
import marshal

marshal.dumps({bytes.fromhex(key): bytes(code) for key, code in codes.to_py()})
`

// Whatever the backend asks the phone for, there is nothing there
const emptyPhone = new Proxy(function () {}, {
  get: (_, name) => (name === "then" ? undefined : emptyPhone),
  apply: async () => null,
})

const phoneGlobals = new Proxy(globalThis, {
  get: (target, name) => (name in target ? target[name] : emptyPhone),
  has: () => true,
})

function copyModules(pyodide, destRoot, files) {
  for (const file of files) {
    const target = `/python/${file}`
    pyodide.FS.mkdirTree(path.posix.dirname(target))
    pyodide.FS.writeFile(target, fs.readFileSync(path.join(destRoot, file)))
  }
}

async function startWorker(name, { destRoot, pyodideRoot, bundles, record }) {
  const output = []
  const log = text => output.push(text)
  const recorded = {}
  try {
    const pyodide = await loadPyodide({
      indexURL: pyodideRoot,
      jsglobals: phoneGlobals,
      // This code has no source to show, so its columns would only take up space
      env: { PYTHONNODEBUGRANGES: "1" },
      stdout: log,
      stderr: log,
    })
    for (const [stage, start] of Object.entries(WORKERS[name])) {
      const loaded = STAGE_BUNDLES[stage]
      const files = loaded.flatMap(bundle => bundles[bundle])
      copyModules(pyodide, destRoot, files)
      pyodide.globals.set("stage", stage)
      pyodide.globals.set("loaded_bundles", loaded)
      const packages = pyodide.runPython(ENTER_STAGE).toJs()
      await pyodide.loadPackage(
        packages.map(pkg => pkg.replace(/^\/python\//, `${destRoot}/`)),
        { errorCallback: log },
      )
      if (record) pyodide.runPython(RECORD)
      await pyodide.runPythonAsync(start)
      if (record) {
        recorded[stage] = Object.entries(pyodide.globals.get("recorded").toJs())
      }
    }
    return { pyodide, recorded }
  } catch (e) {
    throw new Error(
      `The ${name} worker of the mobile backend does not start in Node: ${e.message}\n${output.join("\n")}`,
      { cause: e },
    )
  }
}

// As with the modules, what both workers use ships only once
function splitByBundle({ background, ...mainStages }) {
  const inBackground = new Set(background.map(([key]) => key))
  const inMain = new Set()
  const byBundle = {}
  for (const [stage, codes] of Object.entries(mainStages)) {
    const added = codes.filter(([key]) => !inMain.has(key))
    added.forEach(([key]) => inMain.add(key))
    byBundle[stage] = added.filter(([key]) => !inBackground.has(key))
    byBundle[`${stage}_shared`] = added.filter(([key]) => inBackground.has(key))
  }
  byBundle.background = background.filter(([key]) => !inMain.has(key))
  return byBundle
}

/**
 * Starts the backend of both workers, as on a phone without data or network, to
 * compile ahead the code that `dataclasses` generates there. Writes it beside
 * the modules and returns the bundles with those files, which
 * src/python/dataclass_code.py reads on the phone.
 */
export async function saveDataclassCode({ destRoot, pyodideRoot, bundles }) {
  const options = { destRoot, pyodideRoot, bundles, record: true }
  const main = await startWorker("main", options)
  const background = await startWorker("background", options)
  if (Object.values(main.recorded).every(codes => codes.length === 0)) {
    throw new Error(
      "dataclasses no longer runs the code it generates with exec(). Review src/python/dataclass_code.py.",
    )
  }

  const { pyodide } = main
  const result = { ...bundles }
  for (const [bundle, codes] of Object.entries(
    splitByBundle({ ...main.recorded, ...background.recorded }),
  )) {
    if (codes.length === 0) continue
    const file = `dataclass_code_${bundle}.bin`
    pyodide.globals.set("codes", codes)
    fs.writeFileSync(path.join(destRoot, file), pyodide.runPython(PACK).toJs())
    result[bundle] = [...bundles[bundle], file]
  }

  for (const name of Object.keys(WORKERS)) {
    const started = await startWorker(name, {
      ...options,
      bundles: result,
      record: false,
    })
    const compiled = started.pyodide.globals.get("dataclass_code").compiled_here
    if (compiled > 0) {
      throw new Error(
        `The ${name} worker still compiles the code of ${compiled} dataclasses. Review src/python/dataclass_code.py.`,
      )
    }
  }
  return result
}
