import type {
  SQLiteConnection,
  SQLiteDBConnection,
} from "@capacitor-community/sqlite"
import { Capacitor } from "@capacitor/core"
import { BackupProcessor } from "@/lib/capacitor/plugins"

import { appConsole } from "@/lib/capacitor/appConsole"

import {
  normalizeSqlForMatch,
  bumpWebTxDepth,
  coerceOpenDatabaseParamsForPlatform,
  assertNotWeb,
  isWebPlatform,
  maybeInitWebStore,
  maybePersistWebStore,
  maybeRewriteSqlForWeb,
} from "../sqlite/webDev"

let sqliteConnection: SQLiteConnection | null = null
let currentDb: SQLiteDBConnection | null = null
let currentDbName: string | null = null

// ---------------------------------------------------------------------------
// Cross-worker transaction-span serialization & connection ownership.
//
// On the mobile (Pyodide) build there can be TWO web workers (the main worker
// and a background worker for tracked quote/loan updates). Both route their
// SQLite calls back to THIS module on the main thread, so they share a single
// native RW connection (`currentDb`). SQLite transactions are per-connection,
// therefore while one worker holds an open transaction span (BEGIN issued,
// COMMIT/ROLLBACK not yet), EVERY operation from the other worker (reads
// included) must queue until the span is released. The owner worker passes
// through re-entrantly so its own interleaving is byte-for-byte identical to
// the single-worker behaviour.
// ---------------------------------------------------------------------------
type WorkerId = string

const MAIN_WORKER_ID: WorkerId = "main"

let txOwner: WorkerId | null = null
let readyDbName: string | null = null
const spanWaiters: Array<() => void> = []
const attachWaiters: Array<{
  workerId: WorkerId
  resolve: () => void
  reject: (error: Error) => void
}> = []
const blockedAttachWorkers = new Set<WorkerId>()
let opLock: Promise<void> | null = null

function normalizeDbName(dbName: string): string {
  return dbName.endsWith(".db") ? dbName.slice(0, -3) : dbName
}

function waitForSharedConnection(workerId: WorkerId): Promise<void> {
  return new Promise<void>((resolve, reject) =>
    attachWaiters.push({ workerId, resolve, reject }),
  )
}

function notifySharedConnectionReady(): void {
  for (const waiter of attachWaiters.splice(0, attachWaiters.length)) {
    waiter.resolve()
  }
}

function rejectAttachWaiters(workerId: WorkerId): void {
  for (let i = attachWaiters.length - 1; i >= 0; i--) {
    if (attachWaiters[i].workerId !== workerId) continue
    const [waiter] = attachWaiters.splice(i, 1)
    waiter.reject(attachCancelledError())
  }
}

function attachCancelledError(): Error {
  return new Error("[Bridge][sqlite] Shared connection attach cancelled")
}

// Makes any pending or future attach of a secondary worker fail fast until
// unblocked, so a disconnect never waits on a connection that may not reopen.
export function blockSharedConnectionAttach(workerId: string): void {
  blockedAttachWorkers.add(workerId)
  rejectAttachWaiters(workerId)
}

export function unblockSharedConnectionAttach(workerId: string): void {
  blockedAttachWorkers.delete(workerId)
}

function waitForSpanRelease(): Promise<void> {
  return new Promise<void>(resolve => spanWaiters.push(resolve))
}

function drainSpanWaiters(): void {
  const waiters = spanWaiters.splice(0, spanWaiters.length)
  for (const w of waiters) w()
}

function releaseSpan(): void {
  txOwner = null
  drainSpanWaiters()
}

async function acquireOpLock(): Promise<() => void> {
  while (opLock) {
    await opLock
  }
  let release!: () => void
  opLock = new Promise<void>(resolve => {
    release = () => {
      opLock = null
      resolve()
    }
  })
  return release
}

async function withGate<T>(
  workerId: WorkerId,
  run: () => Promise<T>,
): Promise<T> {
  for (;;) {
    while (txOwner !== null && txOwner !== workerId) {
      await waitForSpanRelease()
    }
    const releaseOp = await acquireOpLock()
    // Re-check after acquiring the op lock: another worker may have opened a
    // transaction span between the wait above and the lock acquisition.
    if (txOwner !== null && txOwner !== workerId) {
      releaseOp()
      continue
    }
    try {
      return await run()
    } finally {
      releaseOp()
    }
  }
}

function classifySql(sql: string): "begin" | "commit" | "rollback" | "other" {
  const sqlForExecution = stripLeadingSqlComments(maybeRewriteSqlForWeb(sql))
  if (!sqlForExecution) return "other"
  const sqlMatch = normalizeSqlForMatch(sqlForExecution)
  if (sqlMatch === "BEGIN" || sqlMatch === "BEGIN TRANSACTION") return "begin"
  if (sqlMatch === "COMMIT" || sqlMatch === "COMMIT TRANSACTION")
    return "commit"
  if (sqlMatch === "ROLLBACK" || sqlMatch === "ROLLBACK TRANSACTION")
    return "rollback"
  return "other"
}

function stripLeadingSqlComments(sql: string): string {
  let rest = sql
  while (true) {
    const trimmed = rest.trimStart()
    if (trimmed.startsWith("--")) {
      const nl = trimmed.indexOf("\n")
      rest = nl >= 0 ? trimmed.slice(nl + 1) : ""
      continue
    }
    if (trimmed.startsWith("/*")) {
      const end = trimmed.indexOf("*/", 2)
      rest = end >= 0 ? trimmed.slice(end + 2) : ""
      continue
    }
    return trimmed
  }
}

// The iOS plugin (8.x) pastes the secret into `PRAGMA key = '...'` without
// escaping it. Version 9 escapes it by itself: remove this when upgrading.
function escapeSqlLiteral(value: string): string {
  return value.replace(/'/g, "''")
}

async function ensureEncryptionSecret(
  passphrase: string,
  dbName: string,
): Promise<void> {
  const platform = Capacitor.getPlatform()
  if (!passphrase) return
  if (isWebPlatform(platform)) return

  const secret = platform === "ios" ? escapeSqlLiteral(passphrase) : passphrase

  try {
    const sqlite = await initSQLite()

    const hasIsSecretStored =
      typeof (sqlite as any).isSecretStored === "function"
    const hasCheck = typeof (sqlite as any).checkEncryptionSecret === "function"
    const hasClear = typeof (sqlite as any).clearEncryptionSecret === "function"

    if (!hasIsSecretStored || !hasCheck) {
      await withTimeout(
        "setEncryptionSecret",
        sqlite.setEncryptionSecret(secret),
        10_000,
      )
      return
    }

    const stored = await withTimeout(
      "isSecretStored",
      sqlite.isSecretStored(),
      10_000,
    )
    if (!stored?.result) {
      await withTimeout(
        "setEncryptionSecret",
        sqlite.setEncryptionSecret(secret),
        10_000,
      )
      return
    }

    const check = await withTimeout(
      "checkEncryptionSecret",
      sqlite.checkEncryptionSecret(secret),
      10_000,
    )

    if (!check?.result) {
      if (hasClear) {
        await withTimeout(
          "clearEncryptionSecret",
          sqlite.clearEncryptionSecret(),
          10_000,
        )
      }
      await withTimeout(
        "setEncryptionSecret",
        sqlite.setEncryptionSecret(secret),
        10_000,
      )
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    if (message.includes(`State for: ${dbName}SQLite.db not correct`)) {
      throw new Error(`[Bridge][sqlite] wrong key for ${dbName}`, {
        cause: error,
      })
    }
    throw error
  }
}

function withTimeout<T>(
  label: string,
  promise: Promise<T>,
  ms: number,
): Promise<T> {
  let timeoutId: ReturnType<typeof setTimeout> | undefined
  const timeoutPromise = new Promise<never>((_, reject) => {
    timeoutId = setTimeout(() => {
      reject(
        new Error(`[Bridge][sqlite] Timeout during ${label} after ${ms}ms`),
      )
    }, ms)
  })

  return Promise.race([promise, timeoutPromise]).finally(() => {
    if (timeoutId) clearTimeout(timeoutId)
  }) as Promise<T>
}

async function initSQLite(): Promise<SQLiteConnection> {
  if (!sqliteConnection) {
    const { CapacitorSQLite, SQLiteConnection: SQLiteConnectionCtor } =
      await import("@capacitor-community/sqlite")
    sqliteConnection = new SQLiteConnectionCtor(CapacitorSQLite)
  }

  await maybeInitWebStore(
    () => sqliteConnection!.initWebStore() as any,
    withTimeout,
    msg => appConsole.debug(msg),
  )

  return sqliteConnection
}

async function persistWebStoreIfNeeded(label: string): Promise<void> {
  if (!sqliteConnection) return
  if (!currentDbName) return

  await maybePersistWebStore(
    () => sqliteConnection!.saveToStore(currentDbName!),
    label,
    (msg, meta) => appConsole.debug(msg, { ...meta, dbName: currentDbName }),
    (msg, meta) => appConsole.warn(msg, { ...meta, dbName: currentDbName }),
  )
}

async function openDatabase(
  dbName: string,
  encrypted: boolean = true,
  mode: string = "no-encryption",
  version: number = 1,
  readonly: boolean = false,
  passphrase?: string | null,
): Promise<SQLiteDBConnection> {
  const platform = Capacitor.getPlatform()
  const effectiveDbName = normalizeDbName(dbName)

  ;({ encrypted, mode } = coerceOpenDatabaseParamsForPlatform(
    platform,
    { encrypted, mode },
    msg => appConsole.warn(msg),
  ))

  appConsole.debug("[Bridge][sqlite] openDatabase start", {
    dbName: effectiveDbName,
    encrypted,
    mode,
    version,
    readonly,
    platform,
  })

  const sqlite = await initSQLite()

  // The JS connection dict can get out of sync with native connections on iOS.
  // This call clears stale entries when native reports inconsistency.
  await sqlite.checkConnectionsConsistency().catch(() => undefined)

  currentDbName = effectiveDbName

  appConsole.debug("[Bridge][sqlite] isConnection", { dbName: effectiveDbName })
  const isConn = await withTimeout(
    "isConnection",
    sqlite.isConnection(effectiveDbName, readonly),
    10_000,
  )
  if (isConn.result) {
    appConsole.debug("[Bridge][sqlite] reusing existing connection", {
      dbName: effectiveDbName,
    })

    // Even if a connection exists in the plugin, it may not be open (e.g. after
    // calling close() we can still see isConnection=true). Ensure secret + open.
    if (encrypted && passphrase) {
      await ensureEncryptionSecret(passphrase, effectiveDbName)
    }

    try {
      const existing = await withTimeout(
        "retrieveConnection",
        sqlite.retrieveConnection(effectiveDbName, readonly),
        10_000,
      )

      try {
        const hasIsDbOpen = typeof (existing as any).isDBOpen === "function"
        const openRes = hasIsDbOpen ? await (existing as any).isDBOpen() : null
        const isOpen =
          typeof openRes === "object" && openRes !== null
            ? !!(openRes as any).result
            : !!openRes
        if (!isOpen) {
          await withTimeout("db.open(reuse)", existing.open(), 15_000)
        }
      } catch {
        // If open-state probing fails, still attempt open (it is usually idempotent).
        await withTimeout("db.open(reuse)", existing.open(), 15_000)
      }

      currentDb = existing
      currentDbName = existing.getConnectionDBName?.() ?? effectiveDbName
      return existing
    } catch (e) {
      appConsole.warn("[Bridge][sqlite] reuse failed; recreating connection", {
        dbName: effectiveDbName,
        error: e,
      })
      await sqlite
        .closeConnection(effectiveDbName, readonly)
        .catch(() => undefined)
      await sqlite.checkConnectionsConsistency().catch(() => undefined)
      // Fall through to createConnection path.
    }
  }

  try {
    if (encrypted && passphrase) {
      await ensureEncryptionSecret(passphrase, effectiveDbName)
    }

    appConsole.debug("[Bridge][sqlite] createConnection", {
      dbName: effectiveDbName,
    })
    const created = await withTimeout(
      "createConnection",
      sqlite.createConnection(
        effectiveDbName,
        encrypted,
        mode,
        version,
        readonly,
      ),
      15_000,
    )
    currentDb = created
    currentDbName = created.getConnectionDBName?.() ?? effectiveDbName
    appConsole.debug("[Bridge][sqlite] connection created, opening...", {
      dbName: effectiveDbName,
    })
    await withTimeout("db.open", created.open(), 15_000)
    await persistWebStoreIfNeeded("openDatabase")
    appConsole.debug("[Bridge][sqlite] openDatabase done", {
      dbName: effectiveDbName,
    })
    return created
  } catch (e) {
    appConsole.error("[Bridge][sqlite] openDatabase failed", {
      dbName: effectiveDbName,
      error: e,
    })
    throw e
  }
}

async function executeSql(
  sql: string,
  values: unknown[] = [],
): Promise<{ changes: number; lastId: number }> {
  if (!currentDb) {
    throw new Error("Database not opened. Call openDatabase first.")
  }

  let effectiveSql = sql
  effectiveSql = maybeRewriteSqlForWeb(effectiveSql)

  const sqlForExecution = stripLeadingSqlComments(effectiveSql)
  if (!sqlForExecution) {
    return { changes: 0, lastId: -1 }
  }

  const sqlMatch = normalizeSqlForMatch(sqlForExecution)
  if (sqlMatch === "BEGIN" || sqlMatch === "BEGIN TRANSACTION") {
    bumpWebTxDepth(1)
    await currentDb.beginTransaction()
    return { changes: 0, lastId: -1 }
  }

  if (sqlMatch === "COMMIT" || sqlMatch === "COMMIT TRANSACTION") {
    bumpWebTxDepth(-1)
    await currentDb.commitTransaction()
    await persistWebStoreIfNeeded("commitTransaction")
    return { changes: 0, lastId: -1 }
  }

  if (sqlMatch === "ROLLBACK" || sqlMatch === "ROLLBACK TRANSACTION") {
    bumpWebTxDepth(-1)
    await currentDb.rollbackTransaction()
    await persistWebStoreIfNeeded("rollbackTransaction")
    return { changes: 0, lastId: -1 }
  }

  // On Android, PRAGMA statements are treated as queries internally and may fail
  // when executed through `run()`/`execute()`.
  if (sqlMatch.startsWith("PRAGMA")) {
    await currentDb.query(sqlForExecution, values)
    await persistWebStoreIfNeeded("executeSql(PRAGMA)")
    return { changes: 0, lastId: -1 }
  }

  const result = await currentDb.run(sqlForExecution, values, false)
  await persistWebStoreIfNeeded("executeSql")
  return {
    changes: result.changes?.changes ?? 0,
    lastId: result.changes?.lastId ?? -1,
  }
}

async function querySql(
  sql: string,
  values: unknown[] = [],
): Promise<unknown[]> {
  if (!currentDb) {
    throw new Error("Database not opened. Call openDatabase first.")
  }

  const sqlForExecution = stripLeadingSqlComments(sql)
  if (!sqlForExecution) return []

  const result = await currentDb.query(sqlForExecution, values)
  return result.values ?? []
}

async function executeBatch(
  statements: string,
  transaction: boolean = true,
): Promise<{ changes: number }> {
  if (!currentDb) {
    throw new Error("Database not opened. Call openDatabase first.")
  }

  const result = await currentDb.execute(statements, transaction)
  await persistWebStoreIfNeeded("executeBatch")
  return { changes: result.changes?.changes ?? 0 }
}

async function exportDatabaseToStaging(
  stagingFileName: string,
): Promise<{ ok: true }> {
  if (!currentDb) {
    throw new Error("Database not opened. Call openDatabase first.")
  }
  assertNotWeb(
    Capacitor.getPlatform(),
    "exportDatabaseToStaging is not supported on web. Use mobile.",
  )

  const deleteResult = await BackupProcessor.deleteFile({
    fileName: stagingFileName,
  })
  if (!deleteResult.success) {
    throw new Error(`Failed to clear staging file: ${stagingFileName}`)
  }

  const stagingPathRes = await BackupProcessor.getFilePath({
    fileName: stagingFileName,
  })
  const stagingPath = stagingPathRes?.path
  if (!stagingPath) throw new Error("Failed to get staging file path")
  if (stagingPathRes.exists) {
    throw new Error(
      `Staging file still exists after cleanup: ${stagingFileName}`,
    )
  }

  const attachSql = `ATTACH DATABASE '${stagingPath.replace(/'/g, "''")}' AS plaintext KEY '';`
  await currentDb.execute(attachSql, false)
  // CapacitorSQLite on Android requires SELECT statements to go through query().
  try {
    await currentDb.query("SELECT sqlcipher_export('plaintext');", [])
  } catch (error) {
    try {
      await currentDb.execute("DETACH DATABASE plaintext;", false)
    } catch (detachError) {
      appConsole.warn(
        "[Bridge][sqlite] Failed to detach staging database after export error",
        { stagingFileName, error: detachError },
      )
    }
    throw error
  }
  await currentDb.execute("DETACH DATABASE plaintext;", false)

  appConsole.debug("[Bridge][sqlite] Exported database to staging", {
    stagingFileName,
  })
  return { ok: true }
}

async function importDatabaseFromStaging(
  dbName: string,
  password: string,
  stagingFileName: string,
  knownMigrations?: string[],
  deleteOnError: boolean = false,
): Promise<{ ok: true }> {
  assertNotWeb(
    Capacitor.getPlatform(),
    "importDatabaseFromStaging is not supported on web. Use mobile.",
  )

  await closeDatabase()

  const stagingPathRes = await BackupProcessor.getFilePath({
    fileName: stagingFileName,
  })
  const stagingPath = stagingPathRes?.path
  if (!stagingPath) throw new Error("Failed to get staging file path")

  const db = await openDatabase(dbName, true, "secret", 1, false, password)
  let attached = false
  let importSucceeded = false
  try {
    await setEncryptionKey(password)

    const attachSql = `ATTACH DATABASE '${stagingPath.replace(/'/g, "''")}' AS plaintext KEY '';`
    await db.execute(attachSql, false)
    attached = true

    const integrityRes = await db.query("PRAGMA plaintext.integrity_check;", [])
    const integrityValues = integrityRes?.values ?? []
    if (integrityValues.length > 0) {
      const firstRow = integrityValues[0] as Record<string, unknown> | undefined
      const firstValue = firstRow ? Object.values(firstRow)[0] : undefined
      if (
        integrityValues.length > 1 ||
        typeof firstValue !== "string" ||
        firstValue.toLowerCase() !== "ok"
      ) {
        throw new Error("CORRUPT_STAGING_DATABASE")
      }
    }

    if (Array.isArray(knownMigrations)) {
      const hasMigrationsTable = await db.query(
        "SELECT name FROM plaintext.sqlite_master WHERE type = 'table' AND name = 'migrations'",
        [],
      )
      if ((hasMigrationsTable?.values?.length ?? 0) > 0) {
        const appliedRes = await db.query(
          "SELECT name FROM plaintext.migrations",
          [],
        )
        const knownSet = new Set(knownMigrations)
        const unknown = Array.from(
          new Set(
            (appliedRes?.values ?? [])
              .map((r: any) => r?.name)
              .filter(
                (n: unknown): n is string =>
                  typeof n === "string" && !knownSet.has(n),
              ),
          ),
        )
        if (unknown.length > 0) {
          throw new Error(
            `MIGRATION_AHEAD_OF_TIME:${unknown.sort().join(", ")}`,
          )
        }
      }
    }

    await db.execute("PRAGMA foreign_keys = OFF;", false)

    const viewsRes = await db.query(
      "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' AND type = 'view'",
      [],
    )
    const tablesRes = await db.query(
      "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' AND type = 'table'",
      [],
    )

    const views: Array<{ name?: string }> = (viewsRes?.values ?? []) as any
    const tables: Array<{ name?: string }> = (tablesRes?.values ?? []) as any
    const total = views.length + tables.length

    if (total > 0) {
      appConsole.warn(
        "[Bridge][sqlite] import: destination not empty; dropping objects",
        {
          count: total,
          names: [...views, ...tables]
            .map(o => o?.name)
            .filter(Boolean)
            .slice(0, 20),
        },
      )
    }

    for (const obj of views) {
      const name = typeof obj?.name === "string" ? obj.name : ""
      if (!name) continue
      const escaped = `"${name.replace(/"/g, '""')}"`
      await db
        .execute(`DROP VIEW IF EXISTS ${escaped};`, false)
        .catch(() => undefined)
    }

    for (const obj of tables) {
      const name = typeof obj?.name === "string" ? obj.name : ""
      if (!name) continue
      const escaped = `"${name.replace(/"/g, '""')}"`
      await db
        .execute(`DROP TABLE IF EXISTS ${escaped};`, false)
        .catch(() => undefined)
    }

    // CapacitorSQLite on Android requires SELECT statements to go through query().
    await db.query("SELECT sqlcipher_export('main', 'plaintext');", [])
    importSucceeded = true
  } finally {
    if (attached) {
      await db
        .execute("DETACH DATABASE plaintext;", false)
        .catch(() => undefined)
    }
    if (!importSucceeded && deleteOnError) {
      await (db as { delete?: () => Promise<void> })
        .delete?.()
        .catch(() => undefined)
    }
    await closeDatabase()
    if (!importSucceeded && deleteOnError) {
      await sqliteConnection?.clearEncryptionSecret().catch(() => undefined)
    }
  }

  appConsole.debug("[Bridge][sqlite] Imported database from staging", {
    stagingFileName,
  })

  return { ok: true }
}

async function deleteDatabase(
  dbName: string,
  password: string,
  clearSecret: boolean = false,
): Promise<void> {
  assertNotWeb(
    Capacitor.getPlatform(),
    "deleteDatabase is not supported on web. Use mobile.",
  )
  await closeDatabase()
  try {
    const db = await openDatabase(dbName, true, "secret", 1, false, password)
    await (db as { delete?: () => Promise<void> }).delete?.()
  } finally {
    await closeDatabase()
    if (clearSecret) {
      await sqliteConnection?.clearEncryptionSecret().catch(() => undefined)
    }
  }
}

async function executeTransaction(
  statements: Array<{ sql: string; values?: unknown[] }>,
): Promise<void> {
  if (!currentDb) {
    throw new Error("Database not opened. Call openDatabase first.")
  }

  bumpWebTxDepth(1)
  await currentDb.beginTransaction()
  try {
    for (const stmt of statements) {
      await currentDb.run(stmt.sql, stmt.values ?? [], false)
    }
    bumpWebTxDepth(-1)
    await currentDb.commitTransaction()
    await persistWebStoreIfNeeded("executeTransaction")
  } catch (error) {
    bumpWebTxDepth(-1)
    await currentDb.rollbackTransaction()
    throw error
  }
}

async function closeDatabase(): Promise<void> {
  readyDbName = null
  const db = currentDb
  const name = currentDbName
  try {
    if (db) {
      await persistWebStoreIfNeeded("closeDatabase").catch(() => undefined)
      await db.close().catch(() => undefined)
    }
  } finally {
    currentDb = null
    currentDbName = null

    // Ensure the native plugin forgets the connection too, otherwise subsequent
    // openDatabase() calls may reuse a closed connection.
    if (sqliteConnection && name) {
      await sqliteConnection.closeConnection(name, false).catch(() => undefined)
    }
  }
}

async function setEncryptionKey(key: string): Promise<void> {
  if (!currentDb) {
    throw new Error("Database not opened. Call openDatabase first.")
  }

  // For native mobile we rely on openDatabase(..., mode="secret", passphrase)
  // which stores the secret and keys the DB during open().
  if (Capacitor.getPlatform() !== "web") return

  // Web dev fallback (unencrypted): keep signature stable.
  void key
}

function createGatedFacade(workerId: WorkerId) {
  return {
    async openDatabase(
      dbName: string,
      encrypted: boolean = true,
      mode: string = "no-encryption",
      version: number = 1,
      readonly: boolean = false,
      passphrase?: string | null,
    ): Promise<SQLiteDBConnection> {
      if (workerId === MAIN_WORKER_ID) {
        return withGate(workerId, async () => {
          readyDbName = null
          const db = await openDatabase(
            dbName,
            encrypted,
            mode,
            version,
            readonly,
            passphrase,
          )
          readyDbName = currentDbName ?? normalizeDbName(dbName)
          notifySharedConnectionReady()
          return db
        })
      }

      // Secondary workers never open natively (they lack the encryption
      // secret); they attach to the main worker's connection once it is ready.
      const requestedDbName = normalizeDbName(dbName)
      for (;;) {
        const attempt = await withGate<{
          db?: SQLiteDBConnection
          wait?: Promise<void>
        }>(workerId, async () => {
          if (blockedAttachWorkers.has(workerId)) throw attachCancelledError()
          if (readyDbName !== null && currentDb) {
            if (readyDbName !== requestedDbName) {
              throw new Error(
                `[Bridge][sqlite] Shared connection is ${readyDbName}, not ${requestedDbName}`,
              )
            }
            return { db: currentDb }
          }
          return { wait: waitForSharedConnection(workerId) }
        })
        if (attempt.db) return attempt.db
        await attempt.wait
      }
    },

    executeSql(
      sql: string,
      values: unknown[] = [],
    ): Promise<{ changes: number; lastId: number }> {
      const cls = classifySql(sql)
      if (cls === "begin") {
        return withGate(workerId, async () => {
          const r = await executeSql(sql, values)
          txOwner = workerId
          return r
        })
      }
      if (cls === "commit" || cls === "rollback") {
        return withGate(workerId, async () => {
          try {
            return await executeSql(sql, values)
          } finally {
            if (txOwner === workerId) releaseSpan()
          }
        })
      }
      return withGate(workerId, () => executeSql(sql, values))
    },

    querySql(sql: string, values: unknown[] = []): Promise<unknown[]> {
      return withGate(workerId, () => querySql(sql, values))
    },

    executeBatch(
      statements: string,
      transaction: boolean = true,
    ): Promise<{ changes: number }> {
      return withGate(workerId, () => executeBatch(statements, transaction))
    },

    executeTransaction(
      statements: Array<{ sql: string; values?: unknown[] }>,
    ): Promise<void> {
      return withGate(workerId, () => executeTransaction(statements))
    },

    async closeDatabase(): Promise<void> {
      return withGate(workerId, async () => {
        // Secondary workers only drop their reference; the main worker owns
        // the native connection.
        if (workerId !== MAIN_WORKER_ID) return
        await closeDatabase()
      })
    },

    setEncryptionKey(key: string): Promise<void> {
      return setEncryptionKey(key)
    },

    exportDatabaseToStaging(stagingFileName: string): Promise<{ ok: true }> {
      return withGate(workerId, () => exportDatabaseToStaging(stagingFileName))
    },

    importDatabaseFromStaging(
      dbName: string,
      password: string,
      stagingFileName: string,
      knownMigrations?: string[],
      deleteOnError: boolean = false,
    ): Promise<{ ok: true }> {
      return withGate(workerId, () =>
        importDatabaseFromStaging(
          dbName,
          password,
          stagingFileName,
          knownMigrations,
          deleteOnError,
        ),
      )
    },

    deleteDatabase(
      dbName: string,
      password: string,
      clearSecret: boolean = false,
    ): Promise<void> {
      return withGate(workerId, () =>
        deleteDatabase(dbName, password, clearSecret),
      )
    },
  }
}

const facadeRegistry = new Map<WorkerId, ReturnType<typeof createGatedFacade>>()

export function getSqliteBridge(
  workerId: string = "main",
): ReturnType<typeof createGatedFacade> {
  let facade = facadeRegistry.get(workerId)
  if (!facade) {
    facade = createGatedFacade(workerId)
    facadeRegistry.set(workerId, facade)
  }
  return facade
}

// Crash-safety: if a worker is terminated mid-span, release any span it held
// and any pending attach so nothing waits on it forever.
export function releaseWorkerSpan(workerId: string): void {
  if (txOwner === workerId) {
    releaseSpan()
  }
  rejectAttachWaiters(workerId)
}

export const sqliteBridge = getSqliteBridge("main")
