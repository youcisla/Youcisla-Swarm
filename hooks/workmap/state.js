// What the work map knows: counts and names for thirteen areas of work.
// Plain data and functions, no Claude Code calls, so Node can test it alone.

export const AREAS = [
  'think', 'plan', 'skills', 'memory', 'safety',
  'read', 'edit', 'shell', 'checks',
  'agents', 'web', 'apps', 'hooks',
]

export const UNHEARD = 'this app has not reported any skill text'

const RECENT = 8
const MAX_FAILURES = 4
const MAX_LOG = 40 // finished steps kept for each area, for its list
const MAX_STEPS = 300
const TRAIL = 3
const MAX_SKILLS = 50
const MAX_NOTICES = 10

const TOOL_AREA = {
  Read: 'read', Glob: 'read', Grep: 'read', LS: 'read', LSP: 'read', NotebookRead: 'read',
  Edit: 'edit', MultiEdit: 'edit', Write: 'edit', NotebookEdit: 'edit',
  WebFetch: 'web', WebSearch: 'web',
  Skill: 'skills',
  // Looks up what the connected apps offer.
  ToolSearch: 'apps', ListMcpResourcesTool: 'apps', ReadMcpResourceTool: 'apps',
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
  'g',
)
// Commands that only name such a program: they install it, look for it or print it.
const NAMED_ONLY = /^\s*(?:\S*\/)?(?:echo|printf|cat|grep|rg|ls|which|type|command|man|git|gh|head|tail|sed|awk|cp|mv|rm|mkdir|touch|cd|apt|apt-get|brew|conda)\s|\s(?:install|uninstall|add|remove|show)\s/
const ASKS_ONLY = /\s(?:--version|--help|-V|-h|--collect-only|--co|--listTests)(?=\s|$)/

/** The command with quoted sentences emptied, so that words in a message are not taken for programs. */
const unquoted = (command) =>
  String(command ?? '').replace(/(-\w*c\s+)?("(?:\\.|[^"\\])*"|'[^']*')/g, (all, runs, quoted) =>
    runs ? `${runs} ${quoted.slice(1, -1)} ` : /\s/.test(all) ? '""' : all)

/** The check that a command runs, as { name, before, after }: what stands around its name. Null for none. */
export function findCheck(command) {
  const text = unquoted(command)
  for (const match of text.matchAll(CHECK)) {
    const at = match.index + match[0].length - match[1].length
    const before = text.slice(0, at)
    const after = text.slice(at + match[1].length)
    if (!NAMED_ONLY.test(before.split(/[;&|\n(]/).pop()) && !ASKS_ONLY.test(after.split(/[;&|\n]/)[0])) return { name: match[1], before, after }
  }
  return null
}

// What Youcisla Swarm's own commands and MCP tools do: [area, name, signal].
const SWARM = {
  plan: ['plan', 'router', 'route'],
  workflow: ['plan', 'workflow'],
  run: ['agents', 'swarm run'],
  consult: ['agents', 'consult'],
  execute: ['agents', 'skill run'],
  memory: ['memory', 'project memory'],
  gate: ['safety', 'safety check', 'decision'],
  check_action: ['safety', 'safety check', 'decision'],
  verify: ['safety', 'skill files check'],
  verify_skills: ['safety', 'skill files check'],
  eval: ['safety', 'skill evaluation'],
}
const SWARM_COMMAND = /(?:^|[\s;&|(/])youcisla-swarm(?: --?\S+(?: [^-\s]\S*)?)*? ([a-z][a-z_-]*)(?=$|[\s;&|)])/

const INSTRUCTIONS = /^(?:CLAUDE(?:\.local)?|AGENTS|MEMORY)\.md$/i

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

function swarm(name) {
  if (!Object.hasOwn(SWARM, name ?? '')) return null
  const [area, label, signal] = SWARM[name]
  return { area, label, signal }
}

export const skillName = (name) => clean(String(name ?? '').split(':').pop())

/**
 * Which area a tool call belongs to and the short name to show for it.
 * `kept` replaces the name in a recording when the name is free text, `isFile`
 * marks a skill loaded by reading its file, and `signal` says that the result
 * holds a routing or safety decision.
 */
export function classify(e) {
  const tool = String(e.tool ?? '')
  if (tool === 'Bash' || tool === 'PowerShell') {
    const own = swarm(SWARM_COMMAND.exec(String(e.command ?? ''))?.[1])
    if (own) return own
    const check = findCheck(e.command)
    if (check) return { area: 'checks', label: clean(check.name) }
    const name = clean(program(e.command))
    return e.description ? { area: 'shell', label: clean(e.description), kept: name } : { area: 'shell', label: name }
  }
  if (tool === 'Read') {
    const path = parts(e.file_path)
    // Reading a skill's file is how a skill is loaded without the Skill tool.
    if (path.at(-1) === 'SKILL.md') return { area: 'skills', label: clean(path.at(-2) ?? 'skill'), isFile: true }
    if (INSTRUCTIONS.test(path.at(-1) ?? '') || (path.includes('memory') && /\.md$/i.test(path.at(-1)))) {
      return { area: 'memory', label: clean(path.at(-1)) }
    }
  }
  if (tool.startsWith('mcp__')) {
    const [, server = '', ...name] = tool.split('__')
    if (/youcisla|agent.foundry/i.test(server)) {
      if (name[0] === 'get_skill') return { area: 'skills', label: skillName(e.skill_id) || 'skill', isFile: true }
      const own = swarm(name[0])
      if (own) return own
    }
    if (/memor(?:y|ies)|recall/i.test(tool)) return { area: 'memory', label: clean([server, name.join('__')].join(': ')) }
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
  let hasHeardSkill = false // whether this app reports skill text at all
  let map
  const reset = () => {
    map = {
      cells: Object.fromEntries(AREAS.map((area) => [area, { count: 0, running: 0, failed: 0 }])),
      running: new Map(),
      recent: [],
      failures: [], // what failed since the last message, newest first
      log: Object.fromEntries(AREAS.map((area) => [area, []])), // finished steps of each area, newest first
      turn: { since: null, until: null }, // the current message, or the last one
      steps: [], // what happened since then, for the path and the timeline
      trail: [],
      skills: [], // names whose text was seen loading
      unseen: new Map(), // skill name -> why its text was not seen loading
      shared: new Map(), // skill name -> where the skills of that name come from
      edits: 0,
      thinkingSince: null,
      worked: 0, // how long all messages took together
      stuck: null, // the same call again and again: { area, label, count, isFailed }
      route: null, // the router's last choice: { name, count }, no name when it chose none
      progress: null, // Claude's own task list: { done, total }
      use: null, // context and cost, and what the last turn added to them
    }
  }
  reset()

  // Sets a value and drops the oldest ones past the limit.
  const limited = (kept, key, value) => {
    kept.delete(key)
    kept.set(key, value)
    if (kept.size > MAX_NOTICES) kept.delete(kept.keys().next().value)
  }

  const addStep = (step) => {
    map.steps.push(step)
    if (map.steps.length > MAX_STEPS) map.steps.shift()
  }

  const remember = (item) => {
    map.recent = [item, ...map.recent].slice(0, RECENT)
    map.log[item.area] = [item, ...map.log[item.area]].slice(0, MAX_LOG)
    if (item.isOk === false) map.failures = [item, ...map.failures].slice(0, MAX_FAILURES)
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
      map.route = null
      map.stuck = null
      map.failures = []
      map.turn = { since: now, until: null }
      map.steps = map.steps.filter((step) => step.to === null)
      journal(now, 'turn')
    },
    turnEnded(now) {
      if (map.thinkingSince !== null) map.worked += now - map.thinkingSince
      map.thinkingSince = null
      map.stuck = null
      map.turn.until = now
      journal(now, 'done')
    },

    /** `owner` is the id of the agent's step that this call belongs to, when it is known. */
    begin({ area, label, kept, isFile = false }, now, isMain = true, owner = undefined) {
      const id = nextId++
      map.cells[area].count += 1
      map.cells[area].running += 1
      const step = { area, isMain, from: now, to: null, isOk: null }
      addStep(step)
      map.running.set(id, { area, label, isFile, since: now, step })
      if (isMain && map.trail[0] !== area) {
        map.trail = [area, ...map.trail.filter((other) => other !== area)].slice(0, TRAIL)
      }
      journal(now, 'begin', id, area, kept ?? label, isMain, isFile, ...(owner === undefined ? [] : [owner]))
      return id
    },

    /** A better name for something already running. */
    rename(id, label, kept, now) {
      const item = map.running.get(id)
      if (!item) return
      item.label = label
      journal(now, 'name', id, kept)
    },

    /**
     * Ends a call once. An id from before a reset is ignored. `isOk` is null
     * when nobody said how it went: that proves neither success nor failure.
     * `isTimed` is false when nobody knows how long it took.
     */
    end(id, isOk, now, isTimed = true) {
      const item = map.running.get(id)
      if (!item) return
      map.running.delete(id)
      Object.assign(item.step, { to: now, isOk, isTimed })
      const cell = map.cells[item.area]
      cell.running -= 1
      if (isOk === false) cell.failed += 1
      else if (item.area === 'edit') map.edits += 1
      else if (item.area === 'checks' && isOk) map.edits = 0
      else if (item.isFile && isOk) rememberSkill(item.label)
      if (item.area === 'skills' && !map.skills.includes(item.label)) {
        limited(map.unseen, item.label, 
          isOk === false ? 'the call failed or was refused'
            : hasHeardSkill ? 'Claude Code did not report it'
              : UNHEARD)
      }
      remember({ id, area: item.area, label: item.label, isOk, ...(isTimed && { ms: Math.max(0, now - item.since) }) })
      journal(now, 'end', id, isOk)
    },

    /** Claude Code handed a skill's text to Claude. A slash command has no call of its own to count. */
    skillLoaded(name, now) {
      hasHeardSkill = true
      const isCalled = [...map.running.values()].some((item) => item.area === 'skills' && item.label === name)
      if (!isCalled) {
        map.cells.skills.count += 1
        addStep({ area: 'skills', isMain: true, from: now, to: now, isOk: true, isPoint: true })
      }
      rememberSkill(name)
      journal(now, 'skill', name)
    },

    sharedName(name, places) {
      limited(map.shared, name, places)
    },

    /** Something that happened at once: a hook's note, a memory, a permission decision. */
    mark(area, label, isOk, now) {
      map.cells[area].count += 1
      if (!isOk) map.cells[area].failed += 1
      addStep({ area, isMain: false, from: now, to: now, isOk, isPoint: true })
      const last = map.recent[0]
      // The same note again would push everything else out of the short list.
      if (last?.ms !== undefined || last?.area !== area || last?.label !== label) remember({ area, label, isOk })
      journal(now, 'mark', area, label, isOk)
    },

    /** Claude makes the same call again and again. A count of 0 says that it moved on. */
    repeated(area, label, count, isFailed, now) {
      map.stuck = count > 0 ? { area, label, count, isFailed } : null
      journal(now, 'stuck', area, label, count, isFailed)
    },

    routed(name, count, now) {
      map.route = { name, count }
      journal(now, 'route', name, count)
    },

    progressed(done, total, now) {
      map.progress = { done, total }
      journal(now, 'steps', done, total)
    },

    /** Totals as Claude Code measured them. Either can be unknown. */
    measured(tokens, usd, now, percent = null) {
      const before = map.use
      const added = (value, old) => (value == null || old == null ? null : value - old)
      map.use = {
        tokens: tokens ?? before?.tokens ?? null,
        usd: usd ?? before?.usd ?? null,
        percent: percent ?? before?.percent ?? null,
        addedTokens: added(tokens, before?.tokens),
        addedUsd: added(usd, before?.usd),
      }
      journal(now, 'use', tokens ?? null, usd ?? null, percent)
    },
  }
}
