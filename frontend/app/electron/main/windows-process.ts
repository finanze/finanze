import { execFile } from "node:child_process"

const TARGET_PROCESS_PREFIXES = ["finanze-server", "finanze-llama-server"]

interface ProcessInfo {
  pid: number
  name: string
}

const run = (command: string, args: string[]) =>
  new Promise<string>((resolve, reject) => {
    execFile(command, args, { windowsHide: true }, (error, stdout) =>
      error ? reject(error) : resolve(stdout),
    )
  })

const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message.trim() : String(error)

// Each line is "image name","pid","session name","session#","memory"
const parseProcess = (line: string): ProcessInfo | null => {
  const match = /^"([^"]*)","(\d+)"/.exec(line.trim())
  return match ? { name: match[1], pid: Number(match[2]) } : null
}

export async function killProcessTree(pid: number): Promise<void> {
  try {
    await run("taskkill", ["/f", "/t", "/pid", pid.toString()])
    console.info(`Terminated #${pid}`)
  } catch (error) {
    console.error(`Failed to terminate #${pid}: ${errorMessage(error)}`)
  }
}

/**
 * Finds and terminates all processes on Windows whose name starts with a specific prefix.
 */
export async function findAndKillProcesses(): Promise<void> {
  let output: string
  try {
    output = await run("tasklist", ["/fo", "csv", "/nh"])
  } catch (error) {
    console.error(`Failed to list processes: ${errorMessage(error)}`)
    return
  }

  const targets = output
    .split("\n")
    .map(parseProcess)
    .filter(
      (proc): proc is ProcessInfo =>
        proc !== null &&
        TARGET_PROCESS_PREFIXES.some(prefix => proc.name.startsWith(prefix)),
    )

  if (targets.length === 0) {
    console.info("No target processes to kill.")
    return
  }

  console.info(`Killing ${targets.map(proc => proc.pid).join(", ")}`)
  await Promise.all(targets.map(proc => killProcessTree(proc.pid)))
}
