// The work map: a pane beside the chat that shows what Claude is doing.
// It watches and never changes a call, a prompt or an answer. It makes no
// network request, reads no file and calls no model. It writes a file only for
// `/work-map export`. See docs/work-map.md.

import { classify, clean, createMap, skillName } from './state.js'
import { pane } from './draw.js'
import { page } from './page.js'
import { createProgress, readDecision, readRoute } from './signals.js'
import {
  MAX_RECORDINGS, append, compare, createRecording, fileName, redactNames, replay, summary,
} from './recording.js'

const PANE = 'work-map'
const TITLE = 'Work map'
const PREFIX = 'recording:'
// At most four drawings a second while things change, one a second while
// something runs, and none at all when idle or closed.
const SETTLE_MS = 250
const TICK_MS = 1000
const USAGE = [
  '/work-map                 show or hide the map',
  '/work-map record on|off   record what the map shows, on this computer',
  '/work-map list            list the recordings, newest first',
  '/work-map replay 1        step through a recording',
  '/work-map compare 2 1     find where two recordings first differ',
  '/work-map export 1        save a recording as a web page in this folder',
  '/work-map sources         what this app reports to the map, and what it does not',
  '/work-map delete 1|all    delete recordings',
].join('\n')

// What Claude Code may or may not tell the map, and what each one feeds.
const SOURCES = {
  notes: 'Hooks and memory notes',
  skills: 'Skill text being loaded',
  checks: 'Permission decisions',
  usage: 'Context and cost of each turn',
}

const progress = createProgress()
const heard = new Set() // the SOURCES that reported something
let hasFinishedTurn = false
const agents = new Map() // agent id -> { label, kept, item }
let recording = null // what is being recorded: { key, data, saved, isCutSaved }
let listed = [] // the keys behind the numbers `/work-map list` last showed
let playing = null // the recording in the pane: { data, title, at }
let isOpen = false
let isDrawQueued = false
let isTicking = false

const map = createMap((now, ...event) => {
  if (recording) append(recording.data, now, ...event)
})

function draw($) {
  tick($)
  if (!isOpen || isDrawQueued) return
  isDrawQueued = true
  $.clock.after(SETTLE_MS, () => {
    isDrawQueued = false
    if (isOpen) $.ui.invalidate('ui.render')
  })
}

function hear($, source) {
  heard.add(source)
  draw($)
}

// Watching must never cost Claude an answer it already has.
function safely(watch) {
  try {
    return watch()
  } catch {
    return undefined
  }
}

function startOver($) {
  map.reset()
  agents.clear()
  progress.reset()
  if (recording) startRecording()
  draw($)
}

/** Areas nothing was heard about after a whole turn, so nobody reads them as empty. */
const silent = () => (hasFinishedTurn && !heard.has('notes') ? ['hooks', 'memory'] : [])

function sources() {
  const rows = Object.entries(SOURCES).map(([key, name]) => `${heard.has(key) ? '✓' : '·'} ${name}`)
  return [
    'Heard from Claude Code so far (✓) or not yet (·):',
    '✓ Tool calls, agents and turns',
    ...rows,
    'A source can be missing because nothing happened, or because your organization turns it off for plugins.',
    'Never reported: a hook that adds nothing for Claude to read, what Claude thinks, and your real bill (cost is an estimate).',
    'Routing is shown when Claude uses the Youcisla Swarm router. Claude choosing a skill by itself leaves no trace of the others it considered.',
  ].join('\n')
}

// Keeps the seconds moving. It stops by itself when nothing runs.
function tick($) {
  if (isTicking || !isOpen || playing || !map.isBusy()) return
  isTicking = true
  $.clock.after(TICK_MS, () => {
    isTicking = false
    if (!isOpen || playing || !map.isBusy()) return
    $.ui.invalidate('ui.render')
    tick($)
  })
}

async function show($) {
  isOpen = true
  await $.ui.open({ id: PANE, title: TITLE, columns: 48 })
  draw($)
}

function startRecording() {
  const now = Date.now()
  const suffix = Math.random().toString(36).slice(2, 6)
  recording = { key: `${PREFIX}${now}:${suffix}`, data: createRecording(now), saved: 0, isCutSaved: false }
}

// Writes what is new, once a turn. Names are masked again before they leave memory.
async function save($) {
  const current = recording
  if (!current || (current.data.events.length === current.saved && current.data.isCut === current.isCutSaved)) return
  const from = current.saved
  // Copy first: events that arrive while this waits belong to the next save.
  const data = { ...current.data, events: current.data.events.map((event) => [...event]) }
  await redactNames(data, from, (text) => $.session.redact(text))
  // Deleted or switched off meanwhile: do not bring it back.
  if (recording !== current) return
  try {
    await $.store.set(current.key, data)
    data.events.forEach((event, i) => (current.data.events[i] = event))
    current.saved = data.events.length
    current.isCutSaved = data.isCut
    for (const key of (await recordings($)).slice(MAX_RECORDINGS)) await $.store.delete(key)
  } catch (error) {
    recording = null
    $.ui.log(`work map: recording stopped, ${error.message}`)
  }
}

/** Keys of the saved recordings, newest first. */
async function recordings($) {
  const startedAt = (key) => Number(key.split(':')[1])
  return (await $.store.keys()).filter((key) => key.startsWith(PREFIX)).sort((a, b) => startedAt(b) - startedAt(a))
}

async function list($) {
  await save($)
  listed = await recordings($)
  if (listed.length === 0) return 'No recordings yet. Start with /work-map record on'
  const rows = []
  for (const [i, key] of listed.entries()) {
    const isNow = recording?.key === key ? ' (recording now)' : ''
    const data = await $.store.get(key)
    rows.push(`${i + 1}. ${data ? summary(data) : 'deleted'}${isNow}`)
  }
  return rows.join('\n')
}

/** The recording behind a number, as last listed. */
async function find($, number) {
  if (listed.length === 0) await list($)
  const key = listed[Number(number) - 1]
  const data = key && (await $.store.get(key))
  return data ? { key, data } : null
}

async function exportPage($, number) {
  const found = await find($, number)
  if (!found) return 'There is no such recording. See /work-map list'
  const name = fileName(found.data)
  await $.fs.write(name, page(found.data))
  return `Saved ${name} in this folder. It opens in any browser and holds the same names as the recording.`
}

async function record($, choice) {
  if (choice === 'on') {
    if (!recording) startRecording()
    await $.store.set('isRecording', true)
    draw($)
    return 'Recording is on, in new sessions too. It keeps names, times and results on this computer. Stop with /work-map record off'
  }
  if (choice === 'off') {
    await save($)
    recording = null
    await $.store.set('isRecording', false)
    draw($)
    return 'Recording is off. Saved recordings stay until you delete them.'
  }
  return `Recording is ${recording ? 'on' : 'off'}.`
}

async function remove($, which) {
  if (which !== 'all' && !(Number(which) >= 1)) return 'Say which: /work-map delete 1, or /work-map delete all'
  let keys
  if (which === 'all') {
    keys = await recordings($)
  } else {
    // A number means nothing before the person has seen the list.
    if (listed.length === 0) return `Pick a number, then delete it:\n${await list($)}`
    const key = listed[Number(which) - 1]
    keys = key ? [key] : []
  }
  // Forget what is in memory too, and keep recording from here.
  if (recording && (which === 'all' || keys.includes(recording.key))) startRecording()
  for (const key of keys) await $.store.delete(key)
  listed = []
  return keys.length === 0 ? 'Nothing to delete.' : `Deleted ${keys.length} ${keys.length === 1 ? 'recording' : 'recordings'}.`
}

// Names come from the list of commands, so this asks once for each skill.
async function checkSharedName($, name) {
  const places = new Set()
  for (const command of await $.command.list()) {
    if (skillName(command.name) !== name) continue
    places.add(command.plugin ?? { user: 'your own files', mcp: 'an MCP server' }[command.source] ?? command.source)
  }
  if (places.size > 1) {
    map.sharedName(name, [...places].map((place) => clean(place)))
    draw($)
  }
}

function controls($, { Box, Text, Button }) {
  if (!playing) return recording ? [Text({ dimColor: true, children: ['● Recording'] })] : []
  const last = playing.data.events.length
  const go = (key, label, hotkey, at) =>
    Button({
      key, label, hotkey, plain: true,
      onPress: () => {
        if (playing) playing.at = Math.min(last, Math.max(0, at(playing.at)))
        $.ui.invalidate('ui.render')
      },
    })
  return [
    Text({ bold: true, wrap: 'truncate', children: [`Replay: ${playing.title}`] }),
    Box({
      flexDirection: 'row',
      columnGap: 2,
      children: [
        go('first', 'Start', 's', () => 0),
        go('back', 'Back', 'b', (at) => at - 1),
        go('next', 'Next', 'n', (at) => at + 1),
        go('last', 'End', 'e', () => last),
        Button({
          key: 'live', label: 'Live', hotkey: 'l', plain: true,
          onPress: () => {
            playing = null
            $.ui.invalidate('ui.render')
          },
        }),
      ],
    }),
    Text({ dimColor: true, children: [`Event ${playing.at} of ${last}`] }),
  ]
}

export function register(on) {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    try {
      await $.command.register({
        name: 'work-map',
        description: 'Show or hide a live map of what Claude is doing, or record and replay it',
        argumentHint: '[record|list|replay|compare|export|sources|delete]',
        immediate: true,
      })
      if ((await $.store.get('isRecording')) === true) startRecording()
      // Come back only for someone who left it open.
      if ((await $.store.get('isOpen')) === true) await show($)
    } catch (error) {
      $.ui.log(`work map: ${error.message}`)
    }
    return started
  })

  on('command.run', { command: 'work-map' }, async ($, e) => {
    const [action, first, second] = (e.args ?? '').trim().split(/\s+/)
    if (action === 'record') return { text: await record($, first) }
    if (action === 'list') return { text: await list($) }
    if (action === 'sources') return { text: sources() }
    if (action === 'export') return { text: await exportPage($, first ?? 1) }
    if (action === 'delete') return { text: await remove($, first) }
    if (action === 'replay') {
      const found = await find($, first ?? 1)
      if (!found) return { text: 'There is no such recording. See /work-map list' }
      playing = { data: found.data, title: summary(found.data), at: found.data.events.length }
      await show($)
      return {}
    }
    if (action === 'compare') {
      const [a, b] = [first ?? '2', second ?? '1']
      const [left, right] = [await find($, a), await find($, b)]
      if (!left || !right) return { text: 'Give two recordings from /work-map list' }
      return { text: compare(left.data, right.data, a, b) }
    }
    if (action) return { text: USAGE }
    if (isOpen) {
      isOpen = false
      playing = null
      await $.ui.close({ id: PANE })
      await $.store.set('isOpen', false)
      return {}
    }
    await show($)
    await $.store.set('isOpen', true)
    return {}
  })

  on('ui.close', async ($, e, next) => {
    const closed = await next(e)
    if (e.id === PANE) {
      isOpen = false
      playing = null
      if (e.origin.kind !== 'unload') await $.store.set('isOpen', false)
    }
    return closed
  })

  on('ui.render', { component: 'Pane' }, async ($, e, next) => {
    if (e.requestId !== PANE) return next(e)
    // A reload of the plugin keeps the pane but starts this file afresh.
    isOpen = true
    const elements = $.ui.resolve(e)
    const shown = playing ? replay(playing.data, playing.at) : { map: map.get(), now: Date.now() }
    return pane(elements, e, shown.map, shown.now, controls($, elements), playing ? [] : silent())
  })

  on('classic.SessionStart', { source: ['clear', 'resume', 'fork'] }, async ($, e, next) => {
    await save($)
    startOver($)
    return next(e)
  })

  // Also how `/clear` arrives where an organization turns the event above off.
  on('session.end', async ($, e, next) => {
    await save($)
    if (e.reason === 'clear') startOver($)
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      map.turnStarted(Date.now())
    } else {
      const agent = agents.get(e.agentId) ?? { label: 'agent', kept: 'agent' }
      if (agent.item === undefined) agent.item = map.begin({ area: 'agents', ...agent }, Date.now())
      agents.set(e.agentId, agent)
    }
    draw($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      map.turnEnded(Date.now())
      hasFinishedTurn = true
      await save($)
    } else {
      const agent = agents.get(e.agentId)
      if (agent) {
        map.end(agent.item, e.reason !== 'error' && e.reason !== 'refusal', Date.now())
        agent.item = undefined
      }
    }
    draw($)
    return next(e)
  })

  // The spawn says what an agent is for. Its turn may already have started.
  on('agent.spawn', async ($, e, next) => {
    const spawned = await next(e)
    if (spawned.agentId !== undefined) {
      const label = clean(e.description || e.subagentType)
      const kept = clean(e.subagentType)
      const item = agents.get(spawned.agentId)?.item
      agents.set(spawned.agentId, { label, kept, item })
      map.rename(item, label, kept, Date.now())
      draw($)
    }
    return spawned
  })

  on('skill.prompt', async ($, e, next) => {
    const name = skillName(e.skill)
    const isNew = !map.get().skills.includes(name)
    map.skillLoaded(name, Date.now())
    hear($, 'skills')
    // Not awaited, so the skill loads without waiting for the answer.
    if (isNew) checkSharedName($, name).catch(() => {})
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    // An agent is followed by its own turn, not by the call that starts it.
    if (e.tool === 'Agent' || e.tool === 'Task') return next(e)
    const isMain = e.agentId === undefined
    const call = classify(e)
    const item = map.begin(call, Date.now(), isMain)
    draw($)
    let isOk = false
    try {
      const result = await next(e)
      isOk = !result.deny && !result.isError
      safely(() => {
        const now = Date.now()
        const route = isOk && readRoute(call, result.result)
        if (route) map.routed(clean(route.name), route.count, now)
        const decision = !result.deny && readDecision(call, result.result)
        if (decision) map.rename(item, `${call.label}: ${decision}`, `${call.label}: ${decision}`, now)
        const steps = isOk && isMain && progress.read(e)
        if (steps) map.progressed(steps.done, steps.total, now)
      })
      return result
    } finally {
      map.end(item, isOk, Date.now())
      draw($)
    }
  })

  // Only looks at the decision: what Claude may do stays exactly as decided.
  on('tool.check', async ($, e, next) => {
    const verdict = await next(e)
    // Without an id somebody is only asking what would happen.
    if (e.tool_use_id === undefined) return verdict
    safely(() => {
      if (verdict.decision !== 'allow') {
        const call = classify({ ...e.input, tool: e.tool })
        const by = verdict.rule ? ' by a rule' : verdict.hook ? ' by a hook' : ''
        const what = verdict.decision === 'deny' ? 'refused' : 'approval asked'
        map.mark('safety', clean(`${what}${by}: ${call.kept ?? call.label}`), verdict.decision !== 'deny', Date.now())
      }
      hear($, 'checks')
    })
    return verdict
  })

  // Text Claude Code adds for Claude by itself: hooks' output and memories.
  on('prompt.attachment', async ($, e, next) => {
    if (e.origin?.kind === 'hook') map.mark('hooks', clean(e.origin.event), true, Date.now())
    else if (/memor/.test(e.type)) map.mark('memory', 'notes added for Claude', true, Date.now())
    hear($, 'notes')
    return next(e)
  })

  on('prompt.context', async ($, e, next) => {
    const count = e.instructionFiles?.length ?? 0
    if (count > 0) map.mark('memory', `${count} instruction ${count === 1 ? 'file' : 'files'} read`, true, Date.now())
    hear($, 'notes')
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    if (e.changed.includes('context') || e.changed.includes('cost')) {
      map.measured(e.context.tokens, e.cost?.usd, Date.now())
      hear($, 'usage')
    }
    return next(e)
  })
}
