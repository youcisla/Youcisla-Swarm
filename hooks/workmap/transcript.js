// Reads the tool calls out of the conversation after Claude Code has written
// them down. Plain functions: nothing here can reach a call before it runs.

import { classify, clean } from './state.js'
import { createProgress, readCheck, readDecision, readRoute, scopeOf } from './signals.js'

// How often the same call may come back before the map says so. Waiting for
// something looks the same as a loop, so equal answers get more patience.
const FAILURES = 3
const ANSWERS = 6
const MAX_DETAILS = 300

const COMMAND_KEYS = ['command', 'file_path', 'notebook_path', 'url', 'query', 'pattern', 'skill', 'description']

/** What a call was asked to do, in one line. */
function asked(input) {
  const key = COMMAND_KEYS.find((name) => typeof input[name] === 'string' && input[name] !== '')
  return key ? clean(input[key], 300) : input.tool
}

/** Turns conversation rows into steps on the map. Reading a row twice is harmless. */
export function createReader(map, lessons = null, proof = null) {
  const progress = createProgress()
  let conversations = new Map() // agent id, or undefined for Claude -> { seen, open, last }
  let details = new Map() // step id on the map -> { ran, why }, the newest only, never recorded

  const of = (agentId) => {
    if (!conversations.has(agentId)) conversations.set(agentId, { seen: new Set(), open: new Map(), last: null })
    return conversations.get(agentId)
  }

  /** Notices the same call with the same outcome in a row. */
  function count(conversation, { call, input }, use, now) {
    const isFailed = use.isError === true
    const same = JSON.stringify([input, isFailed || String(use.text ?? '')])
    const { last } = conversation
    conversation.last = { same, count: last?.same === same ? last.count + 1 : 1, isSaid: last?.isSaid ?? false }
    if (conversation.last.count >= (isFailed ? FAILURES : ANSWERS)) {
      conversation.last.isSaid = true
      map.repeated(call.area, call.kept ?? call.label, conversation.last.count, isFailed, now)
    } else if (conversation.last.isSaid) {
      conversation.last.isSaid = false
      map.repeated(call.area, '', 0, false, now)
    }
  }

  function finish({ item, call, input }, use, now, agentId, isTimed) {
    const isMain = agentId === undefined
    const isOk = use.isError !== true
    const route = isOk && readRoute(call, use.text)
    if (route) map.routed(clean(route.name), route.count, now)
    const decision = isOk && readDecision(call, use.text)
    if (decision) map.rename(item, `${call.label}: ${decision}`, `${call.label}: ${decision}`, now)
    const steps = isOk && isMain && progress.read(input)
    if (steps) map.progressed(steps.done, steps.total, now)
    const went = call.area === 'checks' ? readCheck(input, isOk, use.text) : isOk
    map.end(item, went, now, isTimed)
    if (call.area === 'checks') proof?.checked(scopeOf(input.command), went, agentId)
    else if (call.area === 'edit' && isOk) proof?.edited(input.file_path ?? input.notebook_path, agentId)
    if (isMain && lessons) {
      if (typeof input.command === 'string') lessons.ran(input.command, isOk, String(use.text ?? ''))
      if (call.area === 'edit') lessons.edited()
    }
    details.set(item, { ran: asked(input), why: isOk ? '' : clean(use.text, 300) })
    if (details.size > MAX_DETAILS) details.delete(details.keys().next().value)
  }

  return {
    reset() {
      conversations = new Map()
      details = new Map()
      progress.reset()
    },

    detail: (id) => details.get(id),

    isKnown: (agentId) => conversations.has(agentId),

    /** Calls from before the map was watching are not news. */
    skip(rows, agentId) {
      const { seen } = of(agentId)
      for (const row of rows) for (const use of row.toolUses ?? []) seen.add(use.tool_use_id)
    },

    /**
     * `isTimed` is false when these rows waited to be read, so nobody knows how long a call took.
     * `owner` is the step on the map of the agent these rows belong to.
     */
    read(rows, agentId, now, isTimed, owner) {
      const conversation = of(agentId)
      const { seen, open } = conversation
      const isMain = agentId === undefined
      for (const row of rows) {
        for (const use of row.toolUses ?? []) {
          const id = use.tool_use_id
          if (!seen.has(id)) {
            seen.add(id)
            // An agent is followed by its own turn, not by the call that starts it.
            if (use.tool === 'Agent' || use.tool === 'Task') continue
            const input = { ...use.input, tool: use.tool }
            const call = classify(input)
            open.set(id, { item: map.begin(call, now, isMain, owner), call, input })
          }
          const started = open.get(id)
          if (!started || (use.text === undefined && use.result === undefined && !use.isError)) continue
          open.delete(id)
          finish(started, use, now, agentId, isTimed)
          count(conversation, started, use, now)
        }
      }
    },

    /** The turn is over. A call without an answer by now was interrupted. */
    close(agentId, now) {
      const conversation = of(agentId)
      const { open } = conversation
      conversation.last = null
      for (const { item } of open.values()) map.end(item, null, now)
      open.clear()
    },
  }
}
