// Reads routing, safety and progress out of calls Claude makes anyway.
// Plain functions: they only read what is passed in and never call anything.

const MAX_TEXT = 200_000

function readJson(text) {
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

/** What the Youcisla Swarm router chose, or null when this was no routing. */
export function readRoute(item, answer) {
  if (item.signal !== 'route') return null
  const text = String(answer ?? '').slice(0, MAX_TEXT)
  const names = readJson(text)?.results?.map?.((entry) => String(entry?.skill_id ?? ''))
  if (names) return { name: names[0] ?? '', count: names.length }
  if (/^No skills matched\./m.test(text)) return { name: '', count: 0 }
  const ranked = [...text.matchAll(/^\d+\. (\S+) {2}score=/gm)]
  return ranked.length > 0 ? { name: ranked[0][1], count: ranked.length } : null
}

// Totals that test runners, linters and type checkers print at their end.
const FAILED = /\b[1-9]\d* (?:failed|failing|failures?|errors?)\b|\b(?:failures|errors)=[1-9]|^# fail [1-9]|^FAIL(?:ED)?\b|\berror TS\d+/im
const PASSED = /\b[1-9]\d* (?:passed|passing)\b|^# fail 0\b|\ball checks passed\b|\bno issues found\b|^test result: ok\b|^OK\b/im

/**
 * How a check went: true, false, or null when nobody can tell. A command reports the
 * result of its last part, so `pytest | tail` says "fine" when tests failed. Then only
 * the totals in the answer count.
 */
export function readCheck({ command, run_in_background: isLater }, name, isOk, answer) {
  if (!isOk) return false
  if (isLater) return null
  const plain = String(command ?? '').replace(/"(?:\\.|[^"\\])*"|'[^']*'/g, '""')
  const rest = plain.slice(Math.max(0, plain.indexOf(name)))
  const isHidden = /\|\||[;\n]\s*\S|(?:^|[^&>])&(?![&>\d])/.test(rest) || (/\|/.test(rest) && !/\bpipefail\b/.test(plain))
  if (!isHidden) return true
  const text = String(answer ?? '').slice(-MAX_TEXT)
  return FAILED.test(text) ? false : PASSED.test(text) ? true : null
}

const DECISIONS = { allow: 'allowed', confirm: 'needs your approval', deny: 'denied' }

/** What the Youcisla Swarm safety check answered, or null. */
export function readDecision(item, answer) {
  if (item.signal !== 'decision') return null
  const text = String(answer ?? '').slice(0, MAX_TEXT)
  const word = readJson(text)?.decision ?? /^(allow|confirm|deny): /m.exec(text)?.[1]
  return Object.hasOwn(DECISIONS, word ?? '') ? DECISIONS[word] : null
}

/** Follows Claude's own task list. Each call returns the new count, or null. */
export function createProgress() {
  let created = 0
  let done = new Set()
  return {
    reset() {
      created = 0
      done = new Set()
    },
    read(e) {
      if (e.tool === 'TodoWrite' && Array.isArray(e.todos)) {
        return { done: e.todos.filter((todo) => todo?.status === 'completed').length, total: e.todos.length }
      }
      if (e.tool === 'TaskCreate') created += 1
      else if (e.tool === 'TaskUpdate' && e.status === 'completed') done.add(e.taskId)
      else if (e.tool === 'TaskUpdate' && e.status === 'deleted') {
        created -= 1
        done.delete(e.taskId)
      } else if (e.tool === 'TaskUpdate' && e.status) done.delete(e.taskId)
      else return null
      // Tasks made before the map was loaded were never counted.
      created = Math.max(created, done.size)
      return { done: done.size, total: created }
    },
  }
}
