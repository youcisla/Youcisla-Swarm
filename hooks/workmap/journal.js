// The work map's files for tools other than Claude Code: one per session, in
// your home folder, written by the tool's hooks and read by the terminal map.
//
// Each hook runs in its own process, often several at once, so a file only ever
// grows by whole lines. The first line names the tool; every other line is one
// event as recording.js defines it, with the clock time in front.

import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { TOOLS } from './adapters.js'
import { MAX_EVENTS, MAX_RECORDINGS, append, createRecording } from './recording.js'

const MAX_BYTES = 400_000

export const folder = () =>
  process.env.YOUCISLA_SWARM_MAP_DIR || path.join(os.homedir(), '.local', 'state', 'youcisla-swarm-map')

/** The lines one event becomes. Names pass the same mask as every recording. */
function linesOf(events, now) {
  const masked = createRecording(0)
  for (const event of events) {
    const { kind, id, call } = event
    // A description is free text, so the plain name is kept instead.
    const begin = (at) => append(masked, at, 'begin', id, call.area, call.kept ?? call.label, true, call.isFile === true)
    if (kind === 'begin') begin(now)
    else if (kind === 'end') {
      // A tool that reports a call only once it is over gets both ends here.
      if (event.ms !== undefined) begin(now - event.ms)
      append(masked, now, 'end', id, event.isOk)
    } else if (kind === 'mark') append(masked, now, 'mark', event.area, event.label, event.isOk)
    else if (kind === 'steps') append(masked, now, 'steps', event.done, event.total)
    else append(masked, now, kind)
  }
  return masked.events.map((event) => JSON.stringify(event) + '\n').join('')
}

/** Saves what one hook message says. Everything else in the message is dropped. */
export function write(tool, message, now = Date.now()) {
  const host = TOOLS[tool]
  const session = host.session(message)
  const text = linesOf(host.read(message), now)
  if (!session || !text) return
  const dir = folder()
  const name = `${tool}-${createHash('sha256').update(String(session)).digest('hex').slice(0, 16)}.jsonl`
  const file = path.join(dir, name)
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 })
  let size = 0
  try {
    size = fs.statSync(file).size
  } catch {
    fs.appendFileSync(file, JSON.stringify({ version: 1, tool }) + '\n', { mode: 0o600 })
    for (const old of files().slice(MAX_RECORDINGS)) fs.rmSync(path.join(dir, old), { force: true })
  }
  if (size < MAX_BYTES) fs.appendFileSync(file, text)
}

/** This map's files, last used first. Anything else in the folder is left alone. */
export function files() {
  const dir = folder()
  let names
  try {
    names = fs.readdirSync(dir)
  } catch {
    return []
  }
  const used = (name) => {
    try {
      return fs.statSync(path.join(dir, name)).mtimeMs
    } catch {
      return 0
    }
  }
  return names
    .filter((name) => /^(\w+)-[0-9a-f]{16}\.jsonl$/.test(name) && Object.hasOwn(TOOLS, name.split('-')[0]))
    .map((name) => [name, used(name)])
    .sort((a, b) => b[1] - a[1])
    .map(([name]) => name)
}

/** A file as a recording, so replaying, comparing and exporting work the same. */
export function read(name) {
  const text = fs.readFileSync(path.join(folder(), name), 'utf8')
  const found = []
  for (const line of text.split('\n')) {
    try {
      const event = JSON.parse(line)
      if (Array.isArray(event) && Number.isFinite(event[0])) found.push(event)
    } catch {
      // A line that is still being written.
    }
  }
  // Hooks of calls that run side by side can write in any order.
  found.sort((a, b) => a[0] - b[0])
  const recording = { ...createRecording(found[0]?.[0] ?? 0), tool: name.split('-')[0] }
  recording.isCut = found.length > MAX_EVENTS || text.length >= MAX_BYTES
  recording.events = whole(found.slice(0, MAX_EVENTS), recording.startedAt)
  return recording
}

/** Fills in what hooks leave out, using only what must have happened. */
function whole(events, startedAt) {
  const running = new Set()
  const out = []
  let isInTurn = false
  for (const [time, kind, ...values] of events) {
    const at = time - startedAt
    if (kind === 'turn' || kind === 'done') {
      // A refused call never reports its end, and none outlives its turn.
      for (const id of running) out.push([at, 'end', id, null])
      running.clear()
      isInTurn = kind === 'turn'
    } else if (!isInTurn) {
      // Work is going on, so a message was sent even if no hook said so.
      out.push([at, 'turn'])
      isInTurn = true
    }
    if (kind === 'begin') running.add(values[0])
    if (kind === 'end') running.delete(values[0])
    out.push([at, kind, ...values])
  }
  return out
}

export const remove = (name) => fs.rmSync(path.join(folder(), name), { force: true })
