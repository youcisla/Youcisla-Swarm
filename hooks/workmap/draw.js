// Lays out the pane: the picture or, in a terminal, a circle and bars made of text,
// and a few lines under it. Pure functions that never start a timer.

import { GROUPS, WIDTH, picture, usualHeight } from './picture.js'
import { UNHEARD } from './state.js'

export const NAMES = {
  think: 'Think', plan: 'Plan', skills: 'Skills', memory: 'Memory', safety: 'Safety',
  read: 'Read', edit: 'Edit', shell: 'Shell', checks: 'Checks',
  agents: 'Agents', web: 'Web', apps: 'Apps', hooks: 'Hooks',
}

// The order of the lanes, from what guides the work to what checks it.
const ORDER = [
  'plan', 'skills', 'memory', 'safety', 'read', 'edit', 'think', 'shell', 'checks', 'agents', 'web', 'apps', 'hooks',
]

const SUN = '#ffc21a'
const PLUM = '#2b1237'
// A cell of the app's pane in pixels, about.
const CELL = { width: 7.5, height: 18 }

export function duration(ms) {
  if (ms < 1000) return '<1s'
  const seconds = Math.floor(ms / 1000)
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

/**
 * What each cell shows. Thinking is active only while no tool is at work.
 * `silent` lists areas this app does not report, so an empty cell is not read
 * as "nothing happened".
 */
export function cellsOf(map, silent = []) {
  const most = Math.max(1, ...Object.values(map.cells).map((cell) => cell.count))
  return Object.fromEntries(
    Object.entries(map.cells).map(([area, cell]) => {
      const isActive =
        cell.running > 0 || (area === 'think' && map.thinkingSince !== null && map.running.size === 0)
      const level = cell.count === 0 ? 0 : Math.min(3, Math.ceil((cell.count / most) * 3))
      const note =
        cell.failed > 0 ? `${cell.failed} failed` : cell.running > 1 ? `${cell.running} at once` : isActive ? 'now'
          : cell.count === 0 && silent.includes(area) ? 'not reported' : ''
      return [area, { ...cell, isActive, level, note, step: map.trail.indexOf(area) }]
    }),
  )
}

/**
 * What happened when since the last message, one lane for each area used.
 * Steps that overlap get a row of their own, up to three. A step nobody timed
 * is left out.
 */
export function lanesOf(map, now) {
  const from = map.turn.since ?? now
  const steps = map.steps.filter((step) => step.isTimed !== false)
  const isBusy = map.thinkingSince !== null || map.running.size > 0
  const to = isBusy ? now : Math.max(from, map.turn.until ?? now, ...steps.map((step) => step.to ?? now))
  const lanes = []
  const thinking = gaps(steps.filter((step) => step.isMain && !step.isPoint), from, map.turn.until ?? now, (to - from) / 100)
  if (thinking.length > 0) lanes.push({ area: 'think', rows: 1, bars: thinking })
  for (const area of ORDER) {
    const ends = []
    const bars = steps.filter((step) => step.area === area).map((step) => {
      const start = Math.max(from, step.from)
      let row = ends.findIndex((end) => end <= start)
      if (row < 0) row = ends.length < 3 ? ends.length : 2
      ends[row] = step.to ?? Infinity
      return { from: start, to: step.to, isOk: step.isOk, row }
    })
    if (bars.length > 0) lanes.push({ area, rows: ends.length, bars })
  }
  return { lanes, from, to }
}

/** The times when no tool was at work: Claude was thinking or writing. */
function gaps(steps, from, to, shortest) {
  const out = []
  let end = from
  for (const step of [...steps, { from: to, to }]) {
    if (step.from - end > shortest) out.push({ from: end, to: step.from, row: 0 })
    end = Math.max(end, step.to ?? to)
  }
  return out
}

/** The last moves of the main conversation from one area to the next, oldest first. */
export function movesOf(steps) {
  const path = steps.filter((step) => step.isMain).map((step) => step.area).filter((area, i, all) => area !== all[i - 1])
  return path.slice(-5).flatMap((area, i, all) => (i === 0 ? [] : [[all[i - 1], area]]))
}

/** What Claude is doing in a word, and for how long. */
export function stateOf(map, now, title) {
  const { since, until } = map.turn
  const isThinking = map.thinkingSince !== null && map.running.size === 0
  const isBusy = map.thinkingSince !== null || map.running.size > 0
  const state = title ?? (isBusy && map.stuck ? 'Stuck?' : isThinking ? 'Thinking' : isBusy ? 'Working' : since === null ? 'Ready' : 'Your turn')
  return { state, isThinking, isBusy, time: since === null ? '' : duration((isBusy ? now : (until ?? now)) - since) }
}

// The circle in a terminal: which areas share a row, and the columns they start at.
export const COLUMNS = 45
const SHAPE = [
  ['memory', 8, 'edit', 24], ['skills', 3, 'shell', 28], ['plan', 0, 'apps', 31], [],
  ['read', 0, 'checks', 31], ['web', 3, 'safety', 28], ['agents', 8, 'hooks', 24],
]

/**
 * The circle as text, 9 rows of 45 columns. A row is a list of { text, color, isBold,
 * isDim, isLit, isBad }, and all rows are equally wide.
 */
export function circle(map, now, silent = []) {
  const cells = cellsOf(map, silent)
  const { state, time, isBusy } = stateOf(map, now)
  const colors = Object.fromEntries(GROUPS.flatMap(({ color, areas }) => areas.map((area) => [area, color])))
  const area = (name) => {
    const cell = cells[name]
    const mark = cell.isActive ? '▸' : cell.note === 'not reported' ? '?' : cell.count > 0 ? '●' : '○'
    const count = cell.running > 1 ? ` ×${cell.running}` : cell.count > 0 ? ` ${short(cell.count)}` : ''
    return {
      text: `${mark} ${NAMES[name]}${count}`, bad: cell.failed > 0 ? ` ✗${Math.min(99, cell.failed)}` : '', color: colors[name],
      isBold: cell.isActive, isDim: cell.count === 0 && !cell.isActive, isLit: cell.isActive,
    }
  }
  const row = (pieces) => {
    const out = []
    let column = 0
    for (const [wanted, piece] of pieces) {
      // Long numbers move to the left, so that no row gets wider than the others.
      const { bad = '', ...rest } = piece
      const long = piece.text.length + bad.length
      const start = Math.min(wanted, COLUMNS - long)
      if (start > column) out.push({ text: ' '.repeat(start - column) })
      out.push(rest, ...(bad ? [{ text: bad, isBad: true }] : []))
      column = Math.max(start, column) + long
    }
    return column < COLUMNS ? [...out, { text: ' '.repeat(COLUMNS - column) }] : out
  }
  const names = (left, right) => {
    const [a, b] = [left, right].map((g) => ({ text: GROUPS[g].name, color: GROUPS[g].color, isBold: true }))
    return row([[0, a], [COLUMNS - b.text.length, b]])
  }
  const middle = [state, time, map.use?.percent == null ? '' : `context ${map.use.percent}%`]
  const rows = SHAPE.map(([left, from, right, to], i) => {
    const words = middle[i - 2]
    const center = words ? [[Math.round((COLUMNS - words.length) / 2), { text: words, isBold: i === 2, isDim: i === 4, color: isBusy && i < 4 ? SUN : undefined }]] : []
    return row([...(left ? [[from, area(left)]] : []), ...center, ...(right ? [[to, area(right)]] : [])])
  })
  return [names(0, 1), ...rows, names(3, 2)]
}

/** The last moves in words, or nothing before the first one. */
export function trailOf(map) {
  const moves = movesOf(map.steps)
  return moves.length === 0 ? '' : [moves[0][0], ...moves.map(([, to]) => to)].map((area) => NAMES[area]).join(' → ')
}

/** The same lanes as text, for a terminal: [text, tone] pairs. */
export function bars(map, now, columns = 45) {
  if (map.turn.since === null) return []
  const { lanes, from, to } = lanesOf(map, now)
  const width = Math.max(10, columns - 16)
  const at = (time) => Math.min(width - 1, Math.floor(((time - from) / Math.max(1, to - from)) * width))
  return lanes.map(({ area, bars: list }) => {
    const row = Array(width).fill('·')
    let busy = 0
    for (const bar of list) {
      const end = bar.to ?? now
      busy += end - bar.from
      row.fill(bar.isOk === false ? '✗' : '█', at(bar.from), Math.max(at(bar.from), at(end) - 1) + 1)
    }
    return [`${NAMES[area].padEnd(7)}${row.join('')} ${duration(busy)}`, list.some((bar) => bar.to === null) ? 'now' : 'dim']
  })
}

export function describe(map) {
  const cells = cellsOf(map)
  const used = Object.entries(cells).filter(([, cell]) => cell.count > 0)
  if (used.length === 0) return 'Work map: nothing yet'
  return 'Work map: ' + used.map(([area, cell]) => `${NAMES[area]} ${cell.count}${cell.note ? ` (${cell.note})` : ''}`).join(', ')
}

/** The lines under the map, as [text, tone] pairs. */
export function lines(map, now, limit = 4) {
  const out = []
  if (map.stuck) {
    const { area, label, count, isFailed } = map.stuck
    const what = isFailed ? `failed ${count} times` : `gave the same answer ${count} times`
    out.push([`Claude may be stuck: ${NAMES[area]}: ${label} ${what}`, 'note'])
  }
  const running = [...map.running.values()]
  for (const item of running.slice(0, limit)) {
    out.push([`▸ ${NAMES[item.area]}: ${item.label}  ${duration(now - item.since)}`, 'now'])
  }
  if (running.length > limit) out.push([`  and ${running.length - limit} more`, 'dim'])
  if (map.turn.since === null && running.length === 0) out.push(['Steps appear here as Claude works', 'dim'])
  else if (running.length === 0) {
    out.push(map.thinkingSince === null ? ['Waiting for you', 'dim'] : [`▸ Thinking  ${duration(now - map.thinkingSince)}`, 'now'])
  }
  if (map.route) {
    const { name, count } = map.route
    out.push([name ? `Router: ${name}, first of ${count}` : 'Router: no skill fits this request', 'dim'])
  }
  if (map.progress?.total > 0) out.push([`Task list: ${map.progress.done} of ${map.progress.total} done`, 'dim'])
  if (map.edits > 0) {
    out.push([`${map.edits} ${map.edits === 1 ? 'edit' : 'edits'} since the last passing check`, 'warn'])
  }
  const use = usage(map.use)
  if (use) out.push([use, 'dim'])
  return out
}

const short = (n) => (n < 1000 ? String(n) : `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`)

/** What the last turn cost. Claude Code itself shows how full the context is. */
function usage(use) {
  const parts = []
  if (use?.addedTokens > 0) parts.push(`${short(use.addedTokens)} more tokens in context`)
  if (use?.addedTokens < 0) parts.push(`${short(-use.addedTokens)} fewer tokens in context`)
  if (use?.addedUsd > 0) parts.push(use.addedUsd < 0.01 ? 'under $0.01' : `about $${use.addedUsd.toFixed(2)}`)
  return parts.length > 0 ? `Last turn: ${parts.join(', ')}` : ''
}

/** Things about skills worth knowing, each one a full sentence. */
export function notices(map) {
  // One line for all of them when the app never reports skill text: that is
  // about the app, not about each skill.
  const unheard = [...map.unseen].filter(([, why]) => why === UNHEARD).map(([name]) => name)
  return [
    ...(unheard.length > 0 ? [[`Skill text not seen loading: ${unheard.join(', ')} (${UNHEARD})`, 'note']] : []),
    ...[...map.unseen].filter(([, why]) => why !== UNHEARD).map(([name, why]) => [`${name}: skill text not seen loading (${why})`, 'note']),
    ...[...map.shared].map(([name, places]) => [`More than one skill is named ${name}: ${places.join(', ')}`, 'note']),
  ].slice(-3)
}

/** One finished step as [text, tone, id]. A note has no id. */
const finished = (item) => [
  `${item.isOk ? '✓' : item.isOk === null ? '•' : '✗'} ${NAMES[item.area]}: ${item.label}${item.ms === undefined ? '' : `  ${duration(item.ms)}`}`,
  item.isOk === false ? 'bad' : 'dim',
  item.id,
]

/** This message's failures, then the last results. */
export function history(map) {
  return [...map.failures, ...map.recent.filter((item) => !map.failures.includes(item))].slice(0, 8).map(finished)
}

export const PROBLEMS = 'problems'
export const LESSONS = 'lessons'

/** Every failed step that is still kept, newest first. */
function problems(map) {
  return Object.values(map.log).flat().filter((item) => item.isOk === false).sort((a, b) => (b.id ?? 0) - (a.id ?? 0))
}

/** What can be opened under the map, as [key, label]: lessons, what went wrong, then each kind of work used. */
export function choices(map, lessons = null) {
  const wrong = problems(map).length
  const used = GROUPS.flatMap(({ areas }) => areas).filter((area) => map.cells[area].count > 0)
  return [
    ...(lessons !== null ? [[LESSONS, `★ Lessons${lessons > 0 ? ` ${lessons}` : ''}`]] : []),
    ...(wrong > 0 ? [[PROBLEMS, `✗ Problems ${wrong}`]] : []),
    ...used.map((area) => [area, `${NAMES[area]} ${map.cells[area].count}`]),
  ]
}

/** Everything known about one choice, as [text, tone, id]: how it stands, what runs, what is done. */
export function listOf(map, now, choice) {
  if (choice === PROBLEMS) {
    const found = problems(map).map(finished)
    return found.length > 0 ? found : [['Nothing failed', 'dim']]
  }
  const { count, running, failed } = map.cells[choice]
  const done = map.log[choice].map(finished)
  const timed = map.log[choice].filter((item) => item.ms !== undefined)
  const slowest = timed.toSorted((a, b) => b.ms - a.ms)[0]
  const about = [
    `${NAMES[choice]}: ${count} in this session`,
    ...(running > 0 ? [`${running} running`] : []),
    ...(failed > 0 ? [`${failed} failed since your last message`] : []),
  ]
  return [
    [about.join(', '), 'open'],
    ...(choice === 'edit' && map.edits > 0 ? [[`${map.edits} since the last passing check`, 'warn']] : []),
    ...(timed.length > 2 ? [[`Longest: ${slowest.label}  ${duration(slowest.ms)}`, 'dim']] : []),
    ...[...map.running.values()].filter((item) => item.area === choice).map((item) => [`▸ ${item.label}  ${duration(now - item.since)}`, 'now']),
    ...done,
    ...(count > running + done.length && done.length > 0 ? [[`Only the last ${done.length} are kept`, 'dim']] : []),
  ]
}

export const TONES = {
  now: { weight: 'semibold' },
  warn: { color: 'warning' },
  note: { color: 'warning', wrap: 'wrap' },
  bad: { color: 'error' },
  dim: { dimColor: true },
  open: { wrap: 'wrap' },
}

/**
 * The whole pane, for the app and the room in `e`. `top` goes above the map.
 * `details` makes the results it knows clickable: { has(id), press(id), open: { id, rows } }.
 * `picker` makes the kinds of work clickable: { choice, page, canScrollPart, pick(choice), turn(page), extra }.
 * Its `lessons` are { count, rows }, where `rows` are elements drawn in place of the list.
 *
 * The map stays where it is. A terminal scrolls only the list under it. The apps can
 * scroll nothing but the whole pane, so there the list is cut into pages that fit.
 */
export function pane(elements, e, map, now, top = [], silent = [], details = null, picker = null) {
  const { Box, Text, Button, Svg } = elements
  const { bodyColumns = 64, placement, scroll } = e.props
  const line = ([text, tone]) => Text({ wrap: 'truncate', ...TONES[tone], children: [text] })
  const result = ([text, tone, id]) => {
    if (!details?.has(id)) return [line([text, tone])]
    // A card looks like the text in it. An app that draws no card shows the label.
    const card = Box({ children: [line([text, tone])] })
    const button = Button({ key: `step-${id}`, label: text, plain: true, onPress: () => details.press(id), children: [card] })
    return details.open?.id === id ? [button, ...details.open.rows.map((row) => line([row, 'open']))] : [button]
  }
  const column = (children) => Box({ flexDirection: 'column', children: [...top, ...children] })
  const hasLessons = Boolean(picker?.lessons) && (picker.lessons.count > 0 || picker.lessons.canAsk || picker.choice === LESSONS)
  const choice = picker?.choice === LESSONS && !hasLessons ? null : (picker?.choice ?? null)
  const news = lines(map, now)
  const now_ = news.map(line)
  if (placement === 'widget') return column(now_)

  const isTerminal = e.surface === 'terminal'
  const rows = scroll?.bodyRows ?? 0
  const fixed = [...now_]
  if (map.skills.length > 0) fixed.push(line([`Skills: ${map.skills.slice(-6).join(', ')}`, 'dim']))
  fixed.push(...notices(map).map(line))
  // A note is not cut at the edge, so a long one takes more than one row.
  let used = (map.skills.length > 0 ? 1 : 0) + [...news, ...notices(map)].reduce(
    (sum, [text, tone]) => sum + (tone === 'note' ? Math.ceil(text.length / bodyColumns) : 1), 0)
  // A short pane keeps what is happening and leaves the past out.
  const hasList = !isTerminal || rows >= 24
  const buttons = picker && hasList ? choices(map, hasLessons ? picker.lessons.count : null) : []
  if (buttons.length > 0) {
    // Off the terminal a button is about two rows high.
    const wide = buttons.reduce((sum, [, label]) => sum + label.length + 5, 0)
    used += Math.ceil(wide / (bodyColumns * 0.85)) * (isTerminal ? 1 : 2)
    fixed.push(Box({
      flexDirection: 'row', flexWrap: 'wrap', columnGap: 1,
      children: buttons.map(([key, label]) => Button({
        key: `area-${key}`, label: key === choice ? `▾ ${label}` : label, onPress: () => picker.pick(key),
      })),
    }))
  }
  const isLessons = choice === LESSONS
  const list = !hasList || isLessons ? [] : choice === null ? history(map) : [...listOf(map, now, choice), ...(picker.extra ?? [])]
  /** The list under the map. `taken` is how many rows of the pane are used already. */
  const under = (taken) => {
    if (isLessons && hasList) {
      const { rows: drawn } = picker.lessons
      return isTerminal && picker.canScrollPart ? [...fixed, Box({ flexDirection: 'column', overflowY: 'scroll', paddingRight: 1, children: drawn })] : [...fixed, ...drawn]
    }
    if (list.length === 0) return fixed
    // The rest of the pane must stay shorter than the pane, or nothing would scroll alone.
    if (isTerminal) {
      const free = rows - taken - used - 1
      return free < 3 || !picker?.canScrollPart ? [...fixed, ...list.slice(0, Math.max(3, Math.min(free, choice === null ? 5 : free))).flatMap(result)]
        : [...fixed, Box({ flexDirection: 'column', overflowY: 'scroll', paddingRight: 1, children: list.flatMap(result) })]
    }
    // Two rows stay free for the buttons that turn the page.
    const size = rows > 0 ? Math.max(2, rows - taken - used - 2) : 8
    if (list.length <= size) return [...fixed, ...list.flatMap(result)]
    if (choice === null) return [...fixed, ...list.slice(0, size).flatMap(result)]
    const last = Math.ceil(list.length / size) - 1
    const page = Math.min(picker.page, last)
    const go = (key, label, to) => Button({ key, label, onPress: () => picker.turn(to) })
    return [
      ...fixed,
      ...list.slice(page * size, (page + 1) * size).flatMap(result),
      Box({
        flexDirection: 'row', columnGap: 1,
        children: [
          ...(page > 0 ? [go('newer', 'Newer', page - 1)] : []),
          ...(page < last ? [go('older', 'Older', page + 1)] : []),
          Text({ dimColor: true, children: [`${page + 1} of ${last + 1}`] }),
        ],
      }),
    ]
  }

  if (!isTerminal && Svg) {
    const isShort = placement === 'inline'
    // As wide as the pane, and never so tall that the lines under it are lost.
    const room = isShort ? WIDTH : Math.min(1240, Math.max(300, bodyColumns * CELL.width))
    // An open list needs its share too.
    const tallest = rows > 0 ? Math.max(300, rows * CELL.height * (choice === null ? 0.72 : 0.6)) : Infinity
    const drawn = picture(map, now, { silent, isShort, width: room })
    const width = isShort ? 340 : Math.round(drawn.width * Math.min(1, tallest / usualHeight(room)))
    const { source } = drawn
    // With a height of its own the picture keeps its place while the next one loads.
    // Without it the pane got shorter for a moment, and scrolled back to its top.
    const height = Math.round((drawn.height * width) / drawn.width)
    return column([Svg({ source, alt: describe(map), width, height }), ...under(top.length + Math.ceil(height / CELL.height))])
  }
  if (bodyColumns >= COLUMNS && rows >= 14) {
    const times = rows >= 31 ? bars(map, now).map(line) : []
    const moves = trailOf(map)
    const drawn = [...circle(map, now, silent).map((row) => written(elements, row)), ...(moves ? [line([moves, 'dim'])] : []), ...times]
    return column([...drawn, ...under(top.length + drawn.length)])
  }
  return column([line([describe(map).replace('Work map: ', ''), 'dim']), ...under(top.length + 1)])
}

/** One row of the circle for Claude Code's own terminal. */
function written({ Box, Text }, row) {
  return Box({
    flexDirection: 'row',
    children: row.map(({ text, color, isBold, isDim, isLit, isBad }) =>
      Text({
        ...(isLit ? { backgroundColor: SUN, color: PLUM } : isBad ? { color: 'error' } : isDim ? { dimColor: true } : color ? { color } : {}),
        ...(isBold ? { bold: true } : {}), children: [text],
      })),
  })
}
