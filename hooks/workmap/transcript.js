// Reads the tool calls out of the conversation after Claude Code has written
// them down. Plain functions: nothing here can reach a call before it runs.

import { classify, clean } from './state.js'
import { createProgress, readDecision, readRoute } from './signals.js'

/** Turns conversation rows into steps on the map. Reading a row twice is harmless. */
export function createReader(map) {
  const progress = createProgress()
  let conversations = new Map() // agent id, or undefined for Claude -> { seen, open }

  const of = (agentId) => {
    if (!conversations.has(agentId)) conversations.set(agentId, { seen: new Set(), open: new Map() })
    return conversations.get(agentId)
  }

  function finish({ item, call, input }, use, now, isMain, isTimed) {
    const isOk = use.isError !== true
    const route = isOk && readRoute(call, use.text)
    if (route) map.routed(clean(route.name), route.count, now)
    const decision = isOk && readDecision(call, use.text)
    if (decision) map.rename(item, `${call.label}: ${decision}`, `${call.label}: ${decision}`, now)
    const steps = isOk && isMain && progress.read(input)
    if (steps) map.progressed(steps.done, steps.total, now)
    map.end(item, isOk, now, isTimed)
  }

  return {
    reset() {
      conversations = new Map()
      progress.reset()
    },

    isKnown: (agentId) => conversations.has(agentId),

    /** Calls from before the map was watching are not news. */
    skip(rows, agentId) {
      const { seen } = of(agentId)
      for (const row of rows) for (const use of row.toolUses ?? []) seen.add(use.tool_use_id)
    },

    /** `isTimed` is false when these rows waited to be read, so nobody knows how long a call took. */
    read(rows, agentId, now, isTimed) {
      const { seen, open } = of(agentId)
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
            open.set(id, { item: map.begin(call, now, isMain), call, input })
          }
          const started = open.get(id)
          if (!started || (use.text === undefined && use.result === undefined && !use.isError)) continue
          open.delete(id)
          finish(started, use, now, isMain, isTimed)
        }
      }
    },

    /** The turn is over. A call without an answer by now was interrupted. */
    close(agentId, now) {
      const { open } = of(agentId)
      for (const { item } of open.values()) map.end(item, null, now)
      open.clear()
    },
  }
}
