export type BundledFile = { path: string; data: Uint8Array }

const HEADER_SIZE_BYTES = 4

/**
 * Splits a bundle written by scripts/precompile-python.mjs: header size
 * (uint32, little endian), JSON header with [path, size] pairs and the contents
 * one after another. The files are views over the same buffer, not copies.
 */
export function readModuleBundle(buffer: ArrayBuffer): BundledFile[] {
  const headerSize = new DataView(buffer).getUint32(0, true)
  const header: [string, number][] = JSON.parse(
    new TextDecoder().decode(
      new Uint8Array(buffer, HEADER_SIZE_BYTES, headerSize),
    ),
  )

  let offset = HEADER_SIZE_BYTES + headerSize
  const expectedSize = header.reduce((total, [, size]) => total + size, offset)
  if (expectedSize !== buffer.byteLength) {
    throw new Error(
      `Module bundle has ${buffer.byteLength} bytes, expected ${expectedSize}`,
    )
  }

  return header.map(([path, size]) => {
    const data = new Uint8Array(buffer, offset, size)
    offset += size
    return { path, data }
  })
}
