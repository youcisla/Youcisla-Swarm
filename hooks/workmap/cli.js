#!/usr/bin/env node
// The work map in a terminal, for tools other than Claude Code.
// See docs/work-map.md.

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { TOOLS } from './adapters.js'
import { agentBars, agentLines, crew } from './agents.js'
import { duration, history, lines, notices, trailOf } from './draw.js'
import { files, folder, read, remove, write } from './journal.js'
import { page } from './page.js'
import { CORAL, INK, SOFT, SUN, colorOf } from './picture.js'
import { recapMarkdown, recapText } from './recap.js'
import { compare, fileName, replay, summary } from './recording.js'
import { gifName, gifPage } from './replay-gif.js'
import { sample } from './sample.js'
import { fit, framed, heading, ring, ringSize, rowsOf, times } from './style.js'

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

// The made-up session comes from no tool.
const SAMPLE = { name: 'Sample', silent: [], missing: [] }

/** How much color this terminal shows, in bits, and its size. */
function look() {
  const { stdout, env } = process
  const depth = env.NO_COLOR ? 1 : stdout.isTTY ? stdout.getColorDepth() : 1
  return { depth, columns: stdout.columns || 100, rows: stdout.isTTY ? stdout.rows : Infinity }
}

/** The code for a color, `at` 38 for letters and 48 for what is behind them. */
function code(color, at, depth) {
  const rgb = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16))
  if (depth >= 24) return `${at};2;${rgb.join(';')}`
  if (depth >= 8) return `${at};5;${rgb.reduce((sum, value, i) => sum + Math.round(value / 51) * [36, 6, 1][i], 16)}`
  // With 16 colors the terminal keeps its own background.
  return at === 48 ? (color === SUN ? '7' : '') : { [SUN]: '33', [CORAL]: '31' }[color] ?? ''
}

function paint(row, { depth }) {
  if (depth <= 1) return row.map((piece) => piece.text).join('').trimEnd()
  return row.map(({ text, color, back, isBold }) => {
    const style = [isBold ? '1' : '', color ? code(color, 38, depth) : '', back ? code(back, 48, depth) : ''].filter(Boolean).join(';')
    return style ? `\x1b[${style}m${text}\x1b[0m` : text
  }).join('')
}

/** Rows as text: on the map's own panel where there are colors, bare where there are none. */
const print = (rows, size, width) => (size.depth > 1 ? framed(rows, width + 2) : rows).map((row) => paint(row, size)).join('\n') + '\n'

/** Rows that must fit in `room`: what comes first stays longest, and an empty row goes between two parts. */
function stack(parts, room) {
  const out = []
  for (const part of parts) {
    if (part.length === 0) continue
    const gap = out.length > 0 ? 1 : 0
    const free = room - out.length - gap
    if (free < Math.min(part.length, 3)) break
    out.push(...(gap ? [[]] : []), ...part.slice(0, free))
  }
  return out
}

const SIDE = 62 // the columns of the map when the rest stands beside it

function draw(recording, now, size, hint = '') {
  const tool = TOOLS[recording.tool] ?? SAMPLE
  const { map } = replay(recording)
  const width = Math.min(size.columns - (size.depth > 1 ? 2 : 0), 150)
  const isWide = width >= SIDE + 48
  const below = isWide ? SIDE : Math.min(width, 90)
  const beside = isWide ? width - SIDE - 4 : below
  const whole = isWide ? width : below
  const said = [heading(`${tool.name} work map`, hint || `${duration(now)} so far`, whole)]
  // Two rows are the edge of the panel, two more are the title and the gap under it.
  const room = size.rows - 5
  const shape = ringSize(below, isWide || room >= 40 ? Math.min(room, 17) : Math.min(room, 13))
  const left = [{ text: ' '.repeat(Math.max(0, Math.floor((below - (shape?.columns ?? 0)) / 2))) }]
  const drawn = shape ? ring(map, now, tool.silent, shape).map((row) => [...left, ...row]) : []
  const moves = trailOf(map)
  const state = [
    ...(moves ? [fit([{ text: moves, color: SOFT }], below)] : []), ...rowsOf([...lines(map, now), ...notices(map)], below),
    ...(tool.missing.length > 0 ? rowsOf([[`Not reported by ${tool.name}: ${tool.missing.join(', ')}`, 'open']], below) : []),
  ]
  const steps = rowsOf(history(map), beside)
  const past = steps.length > 0 ? [heading('Last steps', '', beside), ...steps] : []
  const lanes = times(map, now, beside)
  if (!isWide) return print([...said, [], ...stack([drawn, state, lanes, past], room)], size, below)
  const [one, two] = [stack([drawn, state], room), stack([lanes, past], room)]
  const both = Array.from({ length: Math.max(one.length, two.length) }, (_, i) => [...fit(one[i] ?? [], SIDE), { text: '    ' }, ...(two[i] ?? [])])
  return print([...said, [], ...both], size, width)
}

/** Draws over the last picture, so that nothing flickers, and clears what is left of it. */
const show = (text) => process.stdout.write(`\x1b[H${text.trimEnd().replaceAll('\n', '\x1b[K\n')}\x1b[K\x1b[J`)

/** Follows the latest session until Ctrl+C. Reads a file only when it changed. */
function follow() {
  fs.mkdirSync(folder(), { recursive: true, mode: 0o700 })
  let recording = null
  let isStale = true
  const update = () => {
    if (isStale) {
      isStale = false
      const [latest] = files()
      recording = latest ? read(latest) : null
    }
    const text = recording
      ? draw(recording, Date.now() - recording.startedAt, look(), 'Ctrl+C closes')
      : 'Waiting for a session. If the hooks are not set up yet: youcisla-swarm-map setup codex\n'
    show(text)
  }
  let timer = null
  fs.watch(folder(), () => {
    isStale = true
    timer ??= setTimeout(() => {
      timer = null
      update()
    }, 250)
  })
  // Seconds move only while something runs.
  setInterval(() => {
    const map = recording && replay(recording).map
    if (map && (map.running.size > 0 || map.thinkingSince !== null)) update()
  }, 1000)
  process.stdout.on('resize', update)
  const stop = () => {
    process.stdout.write(SCREEN.close)
    process.exit(0)
  }
  process.on('SIGINT', stop)
  process.on('SIGTERM', stop)
  process.stdout.write(SCREEN.open)
  update()
}

const SCREEN = { open: '\x1b[?1049h\x1b[?25l', close: '\x1b[?1049l\x1b[?25h' }

/** Plays the made-up session in about 20 seconds, then leaves its last picture. */
function demo() {
  const { recording } = sample()
  const last = recording.events.length
  const at = (count, hint) => draw({ ...recording, events: recording.events.slice(0, count) }, recording.events[count - 1][0], hint ? look() : { ...look(), rows: Infinity }, hint)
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
    show(at(count, 'made up, Ctrl+C closes'))
  }, 20_000 / last)
}

function agentsText({ recording, asked, answered }) {
  const now = recording.events.at(-1)?.[0] ?? 0
  const found = crew(recording, now, { asked, answered })
  const size = look()
  const width = Math.min(size.columns - 2, 100)
  const bars = agentBars(found, now, width)
  return print([...bars, ...(bars.length > 0 ? [[]] : []), ...rowsOf(agentLines(found, now), width)], size, width)
}

/** The recap with its headings and marks in color. Without colors it is the plain text. */
function recapView(recording) {
  const size = look()
  const text = recapText(recording)
  if (size.depth <= 1) return `${text}\n`
  const width = Math.min(size.columns - 2, 100)
  const colors = { '✓': colorOf('checks'), '✗': CORAL, '•': SOFT }
  return print(text.split('\n').flatMap((line, i, all) => {
    if (i === 0) return [heading('Session recap', line.replace('Session recap: ', ''), width)]
    const mark = line.trim()[0]
    if (colors[mark]) return [fit([{ text: `  ${mark}`, color: colors[mark], isBold: true }, { text: line.slice(3), color: INK }], width)]
    if (line && !line.startsWith(' ') && i < all.length - 1) return [[{ text: line, color: line === 'Not proven' ? SUN : colorOf('plan'), isBold: true }]]
    return rowsOf([[line, 'open']], width)
  }), size, width)
}

/** The recorded sessions, newest first. */
function table() {
  const size = look()
  const width = Math.min(size.columns - 2, 100)
  const rows = files().map((name, i) => {
    const recording = read(name)
    return fit([
      { text: `${i + 1}.`.padEnd(4), color: SUN, isBold: true }, { text: TOOLS[recording.tool].name.padEnd(13), color: colorOf('read') }, { text: summary(recording), color: INK },
    ], width)
  })
  return rows.length > 0 ? print(rows, size, width) : 'No sessions yet. To set one up: youcisla-swarm-map setup codex\n'
}

/** The help, with the commands in color. */
function help() {
  const size = look()
  return HELP.split('\n').map((line) => {
    const [, command, rest] = /^( {2}youcisla-swarm-map.*?)( {2,}.*|)$/.exec(line) ?? []
    return paint(command ? [{ text: command, color: colorOf('read') }, { text: rest }] : [{ text: line, isBold: line.startsWith('Work map') }], size)
  }).join('\n')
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

function main([action, first, second]) {
  if (action === 'hook') return hook(first)
  if (action === 'setup') return setup(first)
  if (action === 'list') return table()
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
    if (action === 'recap') return [first, second].includes('--markdown') ? recapMarkdown(recording) + '\n' : recapView(recording)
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
  if (action === 'help' || action === '--help' || action === '-h') return help()
  return fail(help())
}

const text = main(process.argv.slice(2))
if (text) process.stdout.write(text)
