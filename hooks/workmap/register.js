// The work map: a pane beside the chat that shows what Claude is doing.
// It watches and never changes a call, a prompt or an answer. It makes no
// network request, reads no file and calls no model. See docs/work-map.md.

import { classify, clean, createMap, skillName } from './state.js'
import { pane } from './draw.js'

const PANE = 'work-map'
const TITLE = 'Work map'
// At most four drawings a second while things change, one a second while
// something runs, and none at all when idle or closed.
const SETTLE_MS = 250
const TICK_MS = 1000

const map = createMap()
const agents = new Map() // agent id -> { label, item }
let isOpen = false
let isDrawQueued = false
let isTicking = false

function draw($) {
  tick($)
  if (!isOpen || isDrawQueued) return
  isDrawQueued = true
  $.clock.after(SETTLE_MS, () => {
    isDrawQueued = false
    if (isOpen) $.ui.invalidate('ui.render')
  })
}

// Keeps the seconds moving. It stops by itself when nothing runs.
function tick($) {
  if (isTicking || !isOpen || !map.isBusy()) return
  isTicking = true
  $.clock.after(TICK_MS, () => {
    isTicking = false
    if (!isOpen || !map.isBusy()) return
    $.ui.invalidate('ui.render')
    tick($)
  })
}

async function show($) {
  isOpen = true
  await $.ui.open({ id: PANE, title: TITLE, columns: 48 })
  draw($)
}

export function register(on) {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    try {
      await $.command.register({
        name: 'work-map',
        description: 'Show or hide a live map of what Claude is doing',
        immediate: true,
      })
      // Come back only for someone who left it open.
      if ((await $.store.get('isOpen')) === true) await show($)
    } catch (error) {
      $.ui.log(`work map: ${error.message}`)
    }
    return started
  })

  on('command.run', { command: 'work-map' }, async ($) => {
    if (isOpen) {
      isOpen = false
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
      if (e.origin.kind !== 'unload') await $.store.set('isOpen', false)
    }
    return closed
  })

  on('ui.render', { component: 'Pane' }, async ($, e, next) => {
    if (e.requestId !== PANE) return next(e)
    // A reload of the plugin keeps the pane but starts this file afresh.
    isOpen = true
    return pane($.ui.resolve(e), e, map.get(), Date.now())
  })

  on('classic.SessionStart', { source: ['clear', 'resume', 'fork'] }, async ($, e, next) => {
    map.reset()
    agents.clear()
    draw($)
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      map.turnStarted(Date.now())
    } else {
      const agent = agents.get(e.agentId) ?? { label: 'agent' }
      if (agent.item === undefined) agent.item = map.begin({ area: 'agents', label: agent.label }, Date.now())
      agents.set(e.agentId, agent)
    }
    draw($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      map.turnEnded()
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
      const agent = agents.get(spawned.agentId)
      if (agent) {
        agent.label = label
        const item = map.get().running.get(agent.item)
        if (item) item.label = label
      } else {
        agents.set(spawned.agentId, { label })
      }
      draw($)
    }
    return spawned
  })

  on('skill.prompt', async ($, e, next) => {
    map.skillLoaded(skillName(e.skill))
    draw($)
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    // An agent is followed by its own turn, not by the call that starts it.
    if (e.tool === 'Agent' || e.tool === 'Task') return next(e)
    const item = map.begin(classify(e), Date.now(), e.agentId === undefined)
    draw($)
    let isOk = false
    try {
      const result = await next(e)
      isOk = !result.deny && !result.isError
      return result
    } finally {
      map.end(item, isOk, Date.now())
      draw($)
    }
  })
}
