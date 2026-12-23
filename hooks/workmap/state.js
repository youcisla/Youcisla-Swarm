// What the work map knows: counts and names for ten areas of work.
// Plain data and functions, no Claude Code calls, so Node can test it alone.

export const AREAS = [
  'plan', 'think', 'skills',
  'read', 'edit', 'shell', 'checks',
  'agents', 'web', 'apps',
]

const RECENT = 5
const TRAIL = 3
const MAX_SKILLS = 50
const MAX_NOTICES = 10

const TOOL_AREA = {
  Read: 'read', Glob: 'read', Grep: 'read', LS: 'read', LSP: 'read', NotebookRead: 'read',
  Edit: 'edit', MultiEdit: 'edit', Write: 'edit', NotebookEdit: 'edit',
  WebFetch: 'web', WebSearch: 'web',
  Skill: 'skills',
}

// Programs that check work: tests, linters, type checkers, this repository's gates.
const CHECK = new RegExp(
  '(?:^|[\\s;&|(/])(' +
    [
      'pytest', 'unittest', 'vitest', 'jest', 'mocha', 'playwright test', 'cypress run', 'rspec', 'phpunit',
      'ruff', 'eslint', 'mypy', 'pyright', 'tsc', 'shellcheck', 'golangci-lint', 'pre-commit', 'tox', 'nox',
      'cargo (?:test|check|clippy)', 'go (?:test|vet)', 'dotnet test', 'mvn test', 'gradlew? (?:test|check)',
      'make (?:test|check|lint)', 'node --test',
      '(?:npm|pnpm|yarn|bun)(?: run)? (?:test|lint|typecheck|check)',
      'scripts/check\\.py',
    ].join('|') +
    ')(?=$|[\\s;&|):])',
)

// Control characters and the ones that reorder or hide text.
const UNSAFE = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069]+/g

export function clean(value, limit = 48) {
  const text = String(value ?? '').replace(UNSAFE, ' ').trim()
  const letters = Array.from(text)
  return letters.length > limit ? letters.slice(0, limit - 1).join('') + '…' : text
}

const parts = (path) => String(path ?? '').split(/[\\/]/).filter(Boolean)

function program(command) {
  // Skip leading VAR=value words: they can hold a secret.
  const word = String(command ?? '').trim().split(/\s+/).find((w) => !/^\w+=/.test(w))
  return parts(word).pop() ?? 'command'
}

function host(url) {
  try {
    return new URL(url).hostname
  } catch {
    return 'page'
  }
}

export const skillName = (name) => clean(String(name ?? '').split(':').pop())

/**
 * Which area a tool call belongs to and the short name to show for it.
 * `kept` replaces the name in a recording when the name is free text, and
 * `isFile` marks a skill loaded by reading its file.
 */
export function classify(e) {
  const tool = String(e.tool ?? '')
  if (tool === 'Bash' || tool === 'PowerShell') {
    const check = CHECK.exec(String(e.command ?? ''))
    if (check) return { area: 'checks', label: clean(check[1]) }
    const name = clean(program(e.command))
    return e.description ? { area: 'shell', label: clean(e.description), kept: name } : { area: 'shell', label: name }
  }
  if (tool === 'Read') {
    const path = parts(e.file_path)
    // Reading a skill's file is how a skill is loaded without the Skill tool.
    if (path.at(-1) === 'SKILL.md') return { area: 'skills', label: clean(path.at(-2) ?? 'skill'), isFile: true }
  }
  if (tool.startsWith('mcp__')) {
    const [, server = '', ...name] = tool.split('__')
    const area = /chrome|browser|playwright|puppeteer/i.test(server) ? 'web' : 'apps'
    return { area, label: clean([server, name.join('__')].filter(Boolean).join(': ')) }
  }
  const area = TOOL_AREA[tool]
  if (area === 'skills') return { area, label: skillName(e.skill ?? e.command) || 'skill' }
  if (area === 'web') return { area, label: e.url ? clean(host(e.url)) : 'search' }
  if (area) return { area, label: clean(parts(e.file_path ?? e.notebook_path).pop() ?? tool) }
  // Lists, questions, plan mode and any tool with no better home.
  return { area: 'plan', label: clean(tool) }
}

/** `journal` hears every change as plain data, enough to build the map again. */
export function createMap(journal = () => {}) {
  let nextId = 1
  let map
  const reset = () => {
    map = {
      cells: Object.fromEntries(AREAS.map((area) => [area, { count: 0, running: 0, failed: 0 }])),
      running: new Map(),
      recent: [],
      trail: [],
      skills: [], // names whose text was seen loading
      unseen: new Map(), // skill name -> why its text was not seen loading
      shared: new Map(), // skill name -> where the skills of that name come from
      edits: 0,
      thinkingSince: null,
    }
  }
  reset()

  // Sets a value and drops the oldest ones past the limit.
  const limited = (kept, key, value) => {
    kept.delete(key)
    kept.set(key, value)
    if (kept.size > MAX_NOTICES) kept.delete(kept.keys().next().value)
  }

  const rememberSkill = (name) => {
    map.unseen.delete(name)
    if (name && !map.skills.includes(name)) map.skills = [...map.skills, name].slice(-MAX_SKILLS)
  }

  return {
    reset,
    get: () => map,
    isBusy: () => map.running.size > 0 || map.thinkingSince !== null,

    /** A new message: thinking starts and old failures stop being news. */
    turnStarted(now) {
      for (const cell of Object.values(map.cells)) cell.failed = 0
      map.cells.think.count += 1
      map.thinkingSince = now
      journal(now, 'turn')
    },
    turnEnded(now) {
      map.thinkingSince = null
      journal(now, 'done')
    },

    begin({ area, label, kept, isFile = false }, now, isMain = true) {
      const id = nextId++
      map.cells[area].count += 1
      map.cells[area].running += 1
      map.running.set(id, { area, label, isFile, since: now })
      if (isMain && map.trail[0] !== area) {
        map.trail = [area, ...map.trail.filter((other) => other !== area)].slice(0, TRAIL)
      }
      journal(now, 'begin', id, area, kept ?? label, isMain, isFile)
      return id
    },

    /** A better name for something already running. */
    rename(id, label, kept, now) {
      const item = map.running.get(id)
      if (!item) return
      item.label = label
      journal(now, 'name', id, kept)
    },

    /** Ends a call once. An id from before a reset is ignored. */
    end(id, isOk, now) {
      const item = map.running.get(id)
      if (!item) return
      map.running.delete(id)
      const cell = map.cells[item.area]
      cell.running -= 1
      if (!isOk) cell.failed += 1
      else if (item.area === 'edit') map.edits += 1
      else if (item.area === 'checks') map.edits = 0
      else if (item.isFile) rememberSkill(item.label)
      if (item.area === 'skills' && !map.skills.includes(item.label)) {
        limited(map.unseen, item.label, isOk ? 'Claude Code did not report it' : 'the call failed or was refused')
      }
      const done = { area: item.area, label: item.label, isOk, ms: Math.max(0, now - item.since) }
      map.recent = [done, ...map.recent].slice(0, RECENT)
      journal(now, 'end', id, isOk)
    },

    /** Claude Code handed a skill's text to Claude. A slash command has no call of its own to count. */
    skillLoaded(name, now) {
      const isCalled = [...map.running.values()].some((item) => item.area === 'skills' && item.label === name)
      if (!isCalled) map.cells.skills.count += 1
      rememberSkill(name)
      journal(now, 'skill', name)
    },

    sharedName(name, places) {
      limited(map.shared, name, places)
    },
  }
}
