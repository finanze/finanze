import { Buffer } from "buffer"
import crypto from "crypto"
import fs from "fs"
import path from "path"
import { loadPyodide } from "pyodide"

// The compiler is the Python that Pyodide runs on the phone, so the bytecode
// always matches it. App files keep their source beside the bytecode because
// error reports quote the failing line. Packages and the standard library ship
// only bytecode, as `pyodide py-compile` does, and without the column of each
// instruction, which is of no use without the source.
const COMPILER = `
import importlib.util
import io
import site
import sys
import zipfile
from importlib._bootstrap_external import _code_to_hash_pyc

SITE_PACKAGES = site.getsitepackages()[0]
STDLIB = next(p for p in sys.path if p.endswith(".zip"))


def to_pyc(source, runtime_path):
    code = compile(source, runtime_path, "exec", dont_inherit=True, optimize=0)
    return bytes(_code_to_hash_pyc(code, importlib.util.source_hash(source), False))


def compile_file(source, runtime_path):
    return to_pyc(bytes(source), runtime_path)


def cached_path(file):
    return importlib.util.cache_from_source(file)


def compile_archive(data, runtime_root):
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(bytes(data))) as src,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst,
    ):
        for info in src.infolist():
            content = src.read(info)
            if info.filename.endswith(".py"):
                try:
                    content = to_pyc(content, f"{runtime_root}/{info.filename}")
                    info = zipfile.ZipInfo(info.filename + "c", info.date_time)
                    info.compress_type = zipfile.ZIP_DEFLATED
                except SyntaxError:
                    pass
            dst.writestr(info, content)
    return out.getvalue()
`

// Pyodide refuses Node's Buffer, although it is a Uint8Array
function toBytes(buffer) {
  return new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength)
}

function toBuffer(proxy) {
  const data = proxy.toJs()
  proxy.destroy()
  return Buffer.from(data)
}

async function createCompiler({ withColumns }) {
  const pyodide = await loadPyodide({
    env: withColumns ? {} : { PYTHONNODEBUGRANGES: "1" },
  })
  pyodide.runPython(COMPILER)
  const compileFile = pyodide.globals.get("compile_file")
  const compileArchive = pyodide.globals.get("compile_archive")
  const cachedPath = pyodide.globals.get("cached_path")
  const sitePackages = pyodide.globals.get("SITE_PACKAGES")
  const stdlib = pyodide.globals.get("STDLIB")

  const rewriteArchive = (file, runtimeRoot) =>
    fs.writeFileSync(
      file,
      toBuffer(compileArchive(toBytes(fs.readFileSync(file)), runtimeRoot)),
    )

  return {
    cachedPath,
    compileFile: (source, runtimePath) =>
      toBuffer(compileFile(toBytes(source), runtimePath)),
    compileWheel: file => rewriteArchive(file, sitePackages),
    compileStdlib: file => rewriteArchive(file, stdlib),
  }
}

function listWheels(dir) {
  if (!fs.existsSync(dir)) return []
  return fs
    .readdirSync(dir)
    .filter(name => name.endsWith(".whl"))
    .map(name => path.join(dir, name))
}

function compilePyodideAssets(compiler, pyodideRoot) {
  const lockPath = path.join(pyodideRoot, "pyodide-lock.json")
  if (!fs.existsSync(lockPath)) return

  compiler.compileStdlib(path.join(pyodideRoot, "python_stdlib.zip"))

  const lock = JSON.parse(fs.readFileSync(lockPath, "utf8"))
  const packages = new Map(
    Object.values(lock.packages).map(pkg => [pkg.file_name, pkg]),
  )
  for (const wheel of listWheels(pyodideRoot)) {
    compiler.compileWheel(wheel)
    const pkg = packages.get(path.basename(wheel))
    if (!pkg) continue
    pkg.sha256 = crypto
      .createHash("sha256")
      .update(fs.readFileSync(wheel))
      .digest("hex")
  }
  fs.writeFileSync(lockPath, JSON.stringify(lock))
}

/**
 * Packs files into one: header size (uint32, little endian), JSON header with
 * [path, size] pairs and the contents one after another. The worker reads it
 * with src/lib/pyodide/worker/moduleBundle.ts.
 */
export function packBundle(files) {
  const header = Buffer.from(
    JSON.stringify(files.map(({ name, data }) => [name, data.length])),
  )
  const size = Buffer.alloc(4)
  size.writeUInt32LE(header.length)
  return Buffer.concat([size, header, ...files.map(({ data }) => data)])
}

/** Writes a bundle_<name>.bin for each entry of `bundles` ({ name: files }). */
export async function writeModuleBundles({
  destRoot,
  pyodideRoot,
  wheelsRoot,
  bundles,
  precompile,
}) {
  const compiler = precompile
    ? await createCompiler({ withColumns: true })
    : null

  function readModule(name) {
    const source = { name, data: fs.readFileSync(path.join(destRoot, name)) }
    if (!compiler || !name.endsWith(".py")) return [source]
    return [
      source,
      {
        name: compiler.cachedPath(name),
        data: compiler.compileFile(source.data, `/python/${name}`),
      },
    ]
  }

  for (const [bundle, names] of Object.entries(bundles)) {
    fs.writeFileSync(
      path.join(destRoot, `bundle_${bundle}.bin`),
      packBundle(names.flatMap(readModule)),
    )
  }

  if (precompile) {
    const packageCompiler = await createCompiler({ withColumns: false })
    listWheels(wheelsRoot).forEach(packageCompiler.compileWheel)
    compilePyodideAssets(packageCompiler, pyodideRoot)
  }
}
