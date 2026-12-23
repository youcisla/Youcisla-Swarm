#!/usr/bin/env node
// The work map in a terminal, for tools other than Claude Code.
// See docs/work-map.md.

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { TOOLS } from './adapters.js'
import { agentBars, agentLines, crew } from './agents.js'
import { NAMES, ROWS, bars, cellsOf, history, lines, notices } from './draw.js'
import { files, folder, read, remove, write } from './journal.js'
import { page } from './page.js'
import { recapMarkdown, recapText } from './recap.js'
import { compare, fileName, replay, summary } from './recording.js'
import { gifName, gifPage } from './replay-gif.js'
import { sample } from './sample.js'

const HELP = `Work map for ${Object.values(TOOLS).map((tool) => tool.name).join(', ')}

  youcisla-swarm-map                 follow the latest session in this terminal
  youcisla-swarm-map setup codex     show what to add to the tool's settings
                                     (${Object.keys(TOOLS).join(', ')})
  youcisla-swarm-map list            list the recorded sessions, newest first
  youcisla-swarm-map show 1          print one session's map
  youcisla-swarm-map compare 2 1     find where two sessions first differ
  youcisla-swarm-map export 1        save a session as a web page here
  youcisla-swarm-map delete 1|all    delete recorded sessions
  youcisla-swarm-map recap 1         what changed, what was checked, what was not
                                     (--markdown for a pull request)
  youcisla-swarm-map agents 1        who worked on what
  youcisla-swarm-map gif 1           save a session as a GIF that plays forever,
                                     with counts and times only
  youcisla-swarm-map demo            play a made-up session. recap demo, agents demo
                                     and gif demo work too
`

const STYLES = { now: '1', warn: '33', note: '33', bad: '31', dim: '2' }

// The made-up session comes from no tool.
const SAMPLE = { name: 'Sample', silent: [], missing: [] }

function draw(recording, now, { isColor, columns }) {
  const tool = TOOLS[recording.tool] ?? SAMPLE
  const { map } = replay(recording)
  const cells = cellsOf(map, tool.silent)
  const paint = (style, text) => (isColor && style ? `\x1b[${style}m${text}\x1b[0m` : text)
  const cut = (text) => (Array.from(text).length > columns ? Array.from(text).slice(0, columns - 1).join('') + '…' : text)
  const middle = (text) => {
    const left = Math.floor((9 - text.length) / 2)
    return ' '.repeat(left) + text + ' '.repeat(9 - text.length - left)
  }
  const out = [paint('1', cut(`${tool.name} work map`)), '']
  for (const row of ROWS) {
    const indent = ' '.repeat(((5 - row.length) * 9) / 2)
    const line = (text) => indent + row.map((area) => {
      const cell = cells[area]
      const style = cell.failed > 0 ? '1;31' : cell.isActive ? '30;43' : cell.count === 0 ? '2' : cell.step >= 0 ? '1;33' : ''
      return paint(style, middle(text(cell, area)))
    }).join('')
    out.push(
      line((cell, area) => (cell.isActive ? `▸${NAMES[area]}` : NAMES[area])),
      line((cell) => (cell.failed > 0 ? `✗ ${cell.failed}` : cell.running > 1 ? `×${cell.running}` : String(cell.count || (cell.note ? '?' : '·')))),
      '',
    )
  }
  const below = [
    ...bars(map, now, Math.min(columns, 80)), ...lines(map, now), ...notices(map), ...history(map),
  ]
  return [...out, ...below.map(([text, tone]) => paint(STYLES[tone], tone === 'note' ? text : cut(text))),
    ...(tool.missing.length > 0 ? [paint('2', `Not reported by ${tool.name}: ${tool.missing.join(', ')}`)] : [])].join('\n') + '\n'
}

const look = () => ({ isColor: Boolean(process.stdout.isTTY) && !process.env.NO_COLOR, columns: process.stdout.columns || 100 })

/** Follows the latest session until Ctrl+C. Reads a file only when it changed. */
function follow() {
  fs.mkdirSync(folder(), { recursive: true, mode: 0o700 })
  let recording = null
  let isStale = true
  const paint = () => {
    if (isStale) {
      isStale = false
      const [latest] = files()
      recording = latest ? read(latest) : null
    }
    const text = recording
      ? draw(recording, Date.now() - recording.startedAt, look())
      : 'Waiting for a session. If the hooks are not set up yet: youcisla-swarm-map setup codex\n'
    process.stdout.write(`\x1b[H\x1b[J${text}`)
  }
  let timer = null
  fs.watch(folder(), () => {
    isStale = true
    timer ??= setTimeout(() => {
      timer = null
      paint()
    }, 250)
  })
  // Seconds move only while something runs.
  setInterval(() => {
    const map = recording && replay(recording).map
    if (map && (map.running.size > 0 || map.thinkingSince !== null)) paint()
  }, 1000)
  process.stdout.on('resize', paint)
  const stop = () => {
    process.stdout.write(SCREEN.close)
    process.exit(0)
  }
  process.on('SIGINT', stop)
  process.on('SIGTERM', stop)
  process.stdout.write(SCREEN.open)
  paint()
}

const SCREEN = { open: '\x1b[?1049h\x1b[?25l', close: '\x1b[?1049l\x1b[?25h' }

/** Plays the made-up session in about 20 seconds, then leaves its last picture. */
function demo() {
  const { recording } = sample()
  const last = recording.events.length
  const at = (count) => draw({ ...recording, events: recording.events.slice(0, count) }, recording.events[count - 1][0], look())
  const ending = `\nThis session is made up. More of it: youcisla-swarm-map recap demo, agents demo, gif demo\n`
  if (!process.stdout.isTTY) return at(last) + ending
  let count = 0
  const stop = () => {
    process.stdout.write(SCREEN.close + at(last) + ending)
    process.exit(0)
  }
  process.on('SIGINT', stop)
  process.on('SIGTERM', stop)
  process.stdout.write(SCREEN.open)
  setInterval(() => {
    count += 1
    if (count > last) stop()
    process.stdout.write(`\x1b[H\x1b[J${at(count)}`)
  }, 20_000 / last)
}

function agentsText({ recording, asked, answered }) {
  const now = recording.events.at(-1)?.[0] ?? 0
  const found = crew(recording, now, { asked, answered })
  const { columns } = look()
  return [...agentBars(found, now, Math.min(columns, 80)), ...agentLines(found, now)].map(([text]) => text).join('\n') + '\n'
}

function save(name, text) {
  const file = path.resolve(name)
  fs.writeFileSync(file, text)
  return file
}

function setup(name) {
  const tool = TOOLS[name]
  if (!tool) return fail(`Say which tool: ${Object.keys(TOOLS).join(', ')}`)
  const here = fileURLToPath(import.meta.url)
  if (/[\\/]_npx[\\/]/.test(here)) {
    return fail('npx removes its files later, and the hooks need them. Install first: npm install -g @youcisla/youcisla-swarm')
  }
  const command = `"${process.execPath}" "${here}" hook ${name}`
  return [
    `Add this to ${tool.file}. If the file already has hooks, add these next to them.`,
    '',
    JSON.stringify(tool.config(command), null, 2),
    '',
    tool.after,
    'Then run youcisla-swarm-map in a second terminal.',
    `It records names, times and results in ${folder()}, for the last 10 sessions.`,
    'To stop recording, remove these lines again.',
    '',
  ].join('\n')
}

// A hook must never get in the tool's way: no message, no error, no answer.
function hook(name) {
  try {
    const message = JSON.parse(fs.readFileSync(0, 'utf8'))
    if (TOOLS[name]) write(name, message)
  } catch {
    // Nothing the tool or the person could do about it here.
  }
  return '{}\n'
}

function fail(text) {
  process.exitCode = 1
  return `${text}\n`
}

function find(number) {
  if (number === 'demo') return sample(Date.now())
  const name = files()[Number(number) - 1]
  return name ? { name, recording: read(name) } : null
}

const title = ({ recording }) => `${TOOLS[recording.tool].name}, ${summary(recording)}`

function main([action, first, second]) {
  if (action === 'hook') return hook(first)
  if (action === 'setup') return setup(first)
  if (action === 'list') {
    const rows = files().map((name, i) => `${i + 1}. ${title({ recording: read(name) })}`)
    return rows.length > 0 ? rows.join('\n') + '\n' : 'No sessions yet.\n'
  }
  if (action === undefined && process.stdout.isTTY) return follow()
  if (action === undefined || action === 'show') {
    const found = find(first ?? 1)
    if (!found) return fail('There is no such session. See youcisla-swarm-map list')
    const { recording } = found
    return draw(recording, recording.events.at(-1)?.[0] ?? 0, look())
  }
  if (action === 'demo') return demo()
  if (action === 'recap' || action === 'agents' || action === 'gif') {
    const found = find([first, second].find((word) => word && word !== '--markdown') ?? 1)
    if (!found) return fail('There is no such session. See youcisla-swarm-map list')
    const { recording } = found
    if (action === 'agents') return agentsText(found)
    if (action === 'recap') return ([first, second].includes('--markdown') ? recapMarkdown : recapText)(recording) + '\n'
    return `Saved ${save(gifName(recording.startedAt), gifPage(recording))}\nOpen it in a browser and press "Save GIF".\n`
  }
  if (action === 'compare') {
    const [a, b] = [first ?? '2', second ?? '1']
    const [left, right] = [find(a), find(b)]
    if (!left || !right) return fail('Give two sessions from youcisla-swarm-map list')
    return compare(left.recording, right.recording, a, b) + '\n'
  }
  if (action === 'export') {
    const found = find(first ?? 1)
    if (!found) return fail('There is no such session. See youcisla-swarm-map list')
    return `Saved ${save(fileName(found.recording), page(found.recording))}\n`
  }
  if (action === 'delete') {
    const chosen = first === 'all' ? files() : first ? [find(first)?.name].filter(Boolean) : null
    if (!chosen) return fail('Say which: youcisla-swarm-map delete 1, or delete all')
    chosen.forEach(remove)
    return `Deleted ${chosen.length} ${chosen.length === 1 ? 'session' : 'sessions'}.\n`
  }
  if (action === 'help' || action === '--help' || action === '-h') return HELP
  return fail(HELP)
}

const text = main(process.argv.slice(2))
if (text) process.stdout.write(text)
