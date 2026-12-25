// Recordings of the work map: what is kept, how it is played back, and how two
// are compared. Plain data and functions, no Claude Code calls.
//
// An event is [milliseconds since the start, kind, ...values], as state.js
// journals it. It holds names and never free text: see `kept` in state.js.

import { NAMES, duration } from './draw.js'
import { clean, createMap } from './state.js'

export const MAX_EVENTS = 2000
export const MAX_RECORDINGS = 10

// Where a kind of event keeps its name.
const NAME_AT = { begin: 4, name: 3, skill: 2, mark: 3, stuck: 3, route: 2 }

// Shapes of secrets that could hide in a file, host or tool name.
const SECRETS = [
  /\b(?:sk|pk|rk|ghp|gho|ghu|ghs|github_pat|glpat|xox[a-z]|npm|pypi|hf)[-_][\w-]{8,}/gi,
  /\b(?:AKIA|ASIA|AIza)[\w-]{12,}/g,
  /\beyJ[\w-]{8,}(?:\.[\w-]*)*/g,
  /[\w.+-]+@[\w-]+\.[\w.-]+/g,
  /\b(?=[\w-]*\d)(?=[\w-]*[a-z])[\w-]{24,}/gi,
]

// Hides first and shortens after, or half a secret would no longer look like one.
export function mask(name, limit = 48) {
  return clean(SECRETS.reduce((text, shape) => text.replace(shape, '[hidden]'), clean(name, limit + 200)), limit)
}

export function createRecording(startedAt) {
  // `begin` events may end with the id of the agent's step they belong to. Older recordings do not.
  return { version: 1, startedAt, events: [], isCut: false }
}

/** Adds one event, or marks the recording as cut when it is full. What stays in memory may set a `limit` of its own. */
export function append(recording, now, kind, ...values) {
  if (recording.events.length >= (recording.limit ?? MAX_EVENTS)) {
    recording.isCut = true
    return
  }
  const event = [Math.max(0, now - recording.startedAt), kind, ...values]
  const at = NAME_AT[kind]
  if (at !== undefined) event[at] = mask(event[at])
  recording.events.push(event)
}

/** Runs `redact` over the names from event `from` on. Hides them all if it fails. */
export async function redactNames(recording, from, redact) {
  const named = recording.events.slice(from).filter((event) => NAME_AT[event[1]] !== undefined)
  if (named.length === 0) return
  const names = named.map((event) => event[NAME_AT[event[1]]])
  let safe
  try {
    safe = (await redact(names.join('\n'))).split('\n')
  } catch {
    safe = []
  }
  const isWhole = safe.length === names.length
  named.forEach((event, i) => {
    event[NAME_AT[event[1]]] = isWhole ? safe[i] : '[hidden]'
  })
}

/** The map as it stood after `count` events. The same input gives the same map. */
export function replay(recording, count = recording.events.length) {
  const map = createMap()
  const ids = new Map()
  let now = 0
  for (const [at, kind, ...v] of recording.events.slice(0, count)) {
    now = at
    if (kind === 'turn') map.turnStarted(at)
    else if (kind === 'done') map.turnEnded(at)
    else if (kind === 'begin') ids.set(v[0], map.begin({ area: v[1], label: v[2], isFile: v[4] }, at, v[3]))
    else if (kind === 'name') map.rename(ids.get(v[0]), v[1], v[1], at)
    else if (kind === 'end') map.end(ids.get(v[0]), v[1], at)
    else if (kind === 'skill') map.skillLoaded(v[0], at)
    else if (kind === 'mark') map.mark(v[0], v[1], v[2], at)
    else if (kind === 'stuck') map.repeated(v[0], v[1], v[2], v[3], at)
    else if (kind === 'route') map.routed(v[0], v[1], at)
    else if (kind === 'steps') map.progressed(v[0], v[1], at)
    else if (kind === 'use') map.measured(v[0], v[1], at, v[2])
  }
  return { map: map.get(), now }
}

/** The main conversation's steps in order. Agents' own steps race, so they are left out. */
export function steps(recording) {
  const byId = new Map()
  for (const [at, kind, ...v] of recording.events) {
    if (kind === 'begin' && v[3]) byId.set(v[0], { at, area: v[1], label: v[2], outcome: 'not finished' })
    if (kind === 'route') byId.set(`route ${byId.size}`, { at, area: 'plan', label: 'router', outcome: v[0] || 'no skill fits' })
    const step = byId.get(v[0])
    if (kind === 'name' && step) step.label = v[1]
    if (kind === 'end' && step) {
      step.outcome = v[1] ? 'ok' : v[1] === null ? 'ended, result not reported' : 'failed'
      step.ms = at - step.at
    }
  }
  return [...byId.values()]
}

const say = (step) => (step ? `${NAMES[step.area]}: ${step.label}, ${step.outcome}` : 'nothing, it had ended')

export function compare(a, b, nameA, nameB) {
  const [left, right] = [steps(a), steps(b)]
  const length = Math.max(left.length, right.length)
  let first = 0
  while (first < length && say(left[first]) === say(right[first])) first++
  const out =
    first === length
      ? [`Both took the same ${length} steps with the same results.`]
      : [`The first difference is step ${first + 1}:`, `  ${nameA}  ${say(left[first])}`, `  ${nameB}  ${say(right[first])}`]
  const [cellsA, cellsB] = [replay(a).map.cells, replay(b).map.cells]
  const changed = Object.keys(NAMES).filter((area) => cellsA[area].count !== cellsB[area].count)
  if (changed.length > 0) {
    out.push(`Counts, ${nameA} then ${nameB}:`)
    for (const area of changed) out.push(`  ${NAMES[area]}  ${cellsA[area].count} → ${cellsB[area].count}`)
  }
  if (a.isCut || b.isCut) out.push(`A recording stops after ${MAX_EVENTS} events, so later steps are not compared.`)
  return out.join('\n')
}

function stamp(startedAt) {
  const when = new Date(startedAt)
  const two = (n) => String(n).padStart(2, '0')
  return `${when.getFullYear()}-${two(when.getMonth() + 1)}-${two(when.getDate())} ${two(when.getHours())}:${two(when.getMinutes())}`
}

/** A file name for a recording's page. */
export const fileName = ({ startedAt }) => `work-map-${stamp(startedAt).replace(/[-:]/g, '').replace(' ', '-')}.html`

export function summary(recording) {
  const { events, startedAt, isCut } = recording
  const count = (test) => events.filter(test).length
  const started = count((event) => event[1] === 'begin')
  const failed = count((event) => event[1] === 'end' && event[3] === false)
  return [
    stamp(startedAt),
    duration(events.at(-1)?.[0] ?? 0),
    `${started} ${started === 1 ? 'step' : 'steps'}`,
    ...(failed ? [`${failed} failed`] : []),
    ...(isCut ? ['cut at the limit'] : []),
  ].join(', ')
}
