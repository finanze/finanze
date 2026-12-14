import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// A copy of the published metal history (static.finanze.me/metals/v1) from
// 2022, so the backend never reaches the network for it.
const FIXTURE_DIR = join(import.meta.dirname, '..', 'fixtures', 'metals')

export interface MetalHistoryServer {
    url: string
    close: () => Promise<void>
}

function isoDay(date: Date): string {
    return date.toISOString().slice(0, 10)
}

/** The fixture carried flat up to yesterday, so it is as fresh as the
 * published dataset whatever day the tests run. */
function freshDataset(id: string): string | null {
    let raw: string
    try {
        raw = readFileSync(join(FIXTURE_DIR, `${id}.json`), 'utf-8')
    } catch {
        return null
    }
    const dataset = JSON.parse(raw)
    const last = new Date(`${dataset.dates.at(-1)}T00:00:00Z`)
    const yesterday = new Date()
    yesterday.setUTCDate(yesterday.getUTCDate() - 1)
    const day = new Date(last)
    day.setUTCDate(day.getUTCDate() + 1)
    while (isoDay(day) <= isoDay(yesterday)) {
        if (day.getUTCDay() !== 0 && day.getUTCDay() !== 6) {
            dataset.dates.push(isoDay(day))
            for (const values of Object.values(dataset.values) as unknown[][]) {
                values.push(values.at(-1))
            }
        }
        day.setUTCDate(day.getUTCDate() + 1)
    }
    return JSON.stringify(dataset)
}

export async function startMetalHistoryServer(): Promise<MetalHistoryServer> {
    const server: Server = createServer((request, response) => {
        const match = /^\/metals\/v1\/([A-Z]{3})\.json$/.exec(request.url ?? '')
        const body = match ? freshDataset(match[1]) : null
        if (body === null) {
            response.writeHead(404).end()
            return
        }
        response
            .writeHead(200, { 'Content-Type': 'application/json' })
            .end(body)
    })
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
    const { port } = server.address() as AddressInfo
    return {
        url: `http://127.0.0.1:${port}/metals/v1`,
        close: () =>
            new Promise<void>((resolve) => server.close(() => resolve())),
    }
}
