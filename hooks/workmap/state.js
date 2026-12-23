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

/** Which area a tool call belongs to and the short name to show for it. */
export function classify(e) {
  const tool = String(e.tool ?? '')
  if (tool === 'Bash' || tool === 'PowerShell') {
    const check = CHECK.exec(String(e.command ?? ''))
    if (check) return { area: 'checks', label: clean(check[1]) }
    return { area: 'shell', label: clean(e.description || program(e.command)) }
  }
  if (tool === 'Read') {
    const path = parts(e.file_path)
    // Reading a skill's file is how a skill is loaded without the Skill tool.
    if (path.at(-1) === 'SKILL.md') return { area: 'skills', label: clean(path.at(-2) ?? 'skill') }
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

export function createMap() {
  let nextId = 1
  let map
  const reset = () => {
    map = {
      cells: Object.fromEntries(AREAS.map((area) => [area, { count: 0, running: 0, failed: 0 }])),
      running: new Map(),
      recent: [],
      trail: [],
      skills: [],
      edits: 0,
      thinkingSince: null,
    }
  }
  reset()

  const rememberSkill = (name) => {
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
    },
    turnEnded() {
      map.thinkingSince = null
    },

    begin({ area, label }, now, isMain = true) {
      const id = nextId++
      map.cells[area].count += 1
      map.cells[area].running += 1
      map.running.set(id, { area, label, since: now })
      if (isMain && map.trail[0] !== area) {
        map.trail = [area, ...map.trail.filter((other) => other !== area)].slice(0, TRAIL)
      }
      if (area === 'skills') rememberSkill(label)
      return id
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
      const done = { area: item.area, label: item.label, isOk, ms: Math.max(0, now - item.since) }
      map.recent = [done, ...map.recent].slice(0, RECENT)
    },

    /** A skill loaded by its slash command, with no tool call to follow. */
    skillLoaded(name) {
      for (const item of map.running.values()) {
        if (item.area === 'skills' && item.label === name) return
      }
      map.cells.skills.count += 1
      rememberSkill(name)
    },
  }
}
