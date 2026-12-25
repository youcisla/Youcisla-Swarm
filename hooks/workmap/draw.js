// Lays out the pane: the picture or, in a terminal, a ring and bars made of text, and
// what is under it. style.js says how it looks. Pure functions that never start a timer.

import { CORAL, GROUPS, INK, SUN, WIDTH, colorOf, picture, usualHeight } from './picture.js'
import { UNHEARD } from './state.js'
import { heading, kit, ring, ringSize, rowsOf, times, written } from './style.js'

export const NAMES = {
  think: 'Think', plan: 'Plan', skills: 'Skills', memory: 'Memory', safety: 'Safety',
  read: 'Read', edit: 'Edit', shell: 'Shell', checks: 'Checks',
  agents: 'Agents', web: 'Web', apps: 'Apps', hooks: 'Hooks',
}

// The order of the lanes, from what guides the work to what checks it.
const ORDER = [
  'plan', 'skills', 'memory', 'safety', 'read', 'edit', 'think', 'shell', 'checks', 'agents', 'web', 'apps', 'hooks',
]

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

/** The last moves in words, or nothing before the first one. */
export function trailOf(map) {
  const moves = movesOf(map.steps)
  return moves.length === 0 ? '' : [moves[0][0], ...moves.map(([, to]) => to)].map((area) => NAMES[area]).join(' → ')
}

export function describe(map) {
  const cells = cellsOf(map)
  const used = Object.entries(cells).filter(([, cell]) => cell.count > 0)
  if (used.length === 0) return 'Work map: nothing yet'
  return 'Work map: ' + used.map(([area, cell]) => `${NAMES[area]} ${cell.count}${cell.note ? ` (${cell.note})` : ''}`).join(', ')
}

/**
 * The lines under the map, as [text, tone, id, more]. `more` holds the parts of a line that
 * can be drawn as columns: a step { mark, area, label, ms }, or a number for a tile.
 */
export function lines(map, now, limit = 4) {
  const out = []
  if (map.stuck) {
    const { area, label, count, isFailed } = map.stuck
    const what = isFailed ? `failed ${count} times` : `gave the same answer ${count} times`
    out.push([`Claude may be stuck: ${NAMES[area]}: ${label} ${what}`, 'note'])
  }
  const running = [...map.running.values()]
  for (const item of running.slice(0, limit)) {
    out.push(ongoing(item, now))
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
  if (map.progress?.total > 0) {
    const { done, total } = map.progress
    out.push([`Task list: ${done} of ${total} done`, 'dim', undefined, { done, total, tile: ['Task list', `${done} of ${total}`] }])
  }
  if (map.edits > 0) {
    const what = map.edits === 1 ? 'edit' : 'edits'
    out.push([`${map.edits} ${what} since the last passing check`, 'warn', undefined, { tile: ['Not checked yet', `${map.edits} ${what}`] }])
  }
  const parts = usage(map.use)
  if (parts.length > 0) out.push([`Last turn: ${parts.join(', ')}`, 'dim', undefined, { tile: ['Last turn', parts.join(', ').replace(' in context', '')] }])
  return out
}

export const short = (n) => (n < 1000 ? String(n) : `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`)

/** What the last turn cost. Claude Code itself shows how full the context is. */
function usage(use) {
  const parts = []
  if (use?.addedTokens > 0) parts.push(`${short(use.addedTokens)} more tokens in context`)
  if (use?.addedTokens < 0) parts.push(`${short(-use.addedTokens)} fewer tokens in context`)
  if (use?.addedUsd > 0) parts.push(use.addedUsd < 0.01 ? 'under $0.01' : `about $${use.addedUsd.toFixed(2)}`)
  return parts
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

/** One step as [text, tone, id, more]. A note has no id. */
const step = (mark, { area, label, id, ms }, tone) =>
  [`${mark} ${NAMES[area]}: ${label}${ms === undefined ? '' : `  ${duration(ms)}`}`, tone, id, { mark, area, label, ms }]
const ongoing = ({ area, label, since }, now) => step('▸', { area, label, ms: now - since }, 'now')
const finished = (item) => step(item.isOk ? '✓' : item.isOk === null ? '•' : '✗', item, item.isOk === false ? 'bad' : 'dim')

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
    ...(timed.length > 2 ? [[`Longest: ${slowest.label}, ${duration(slowest.ms)}`, 'dim']] : []),
    ...[...map.running.values()].filter((item) => item.area === choice).map((item) => ongoing(item, now)),
    ...done,
    ...(count > running + done.length && done.length > 0 ? [[`Only the last ${done.length} are kept`, 'dim']] : []),
  ]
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
  const { Box, Button, Svg } = elements
  const { bodyColumns = 64, placement, scroll } = e.props
  const isTerminal = e.surface === 'terminal'
  const { say, card, chip, chips, tile, list: drawList, framedPicture } = kit(elements, isTerminal)
  const width = bodyColumns - 2
  /** The steps one under the other. The ones with details open on a click. */
  const results = (entries) => drawList(entries, width).flatMap((drawn, i) => {
    const [text, , id] = entries[i]
    if (!details?.has(id)) return [drawn]
    // An app that draws no card shows the label.
    const button = Button({ key: `step-${id}`, label: text, plain: true, onPress: () => details.press(id), children: [Box({ flexDirection: 'column', children: [drawn] })] })
    return details.open?.id !== id ? [button] : [button, Box({
      flexDirection: 'column', paddingLeft: 3, paddingRight: 1, children: details.open.rows.map((row) => say(row, { wrap: 'wrap', mono: true })),
    })]
  })
  const column = (children) => Box({ flexDirection: 'column', children: [...top, ...children] })
  /** In an app the parts of the card stand apart, and the lines of one part do not. */
  const together = (children) => (isTerminal ? children : [Box({ flexDirection: 'column', children })])
  const hasLessons = Boolean(picker?.lessons) && (picker.lessons.count > 0 || picker.lessons.canAsk || picker.choice === LESSONS)
  const choice = picker?.choice === LESSONS && !hasLessons ? null : (picker?.choice ?? null)
  const news = lines(map, now)
  if (placement === 'widget') return column([card(drawList(news, width))])

  const rows = scroll?.bodyRows ?? 0
  // An app shows the numbers as tiles, side by side.
  const tiles = isTerminal || choice !== null ? [] : news.filter(([, , , more]) => more?.tile)
  const said = [
    ...news.filter((entry) => !tiles.includes(entry) && (isTerminal || choice === null || !entry[3]?.tile)),
    ...(map.skills.length > 0 ? [[`Skills: ${map.skills.slice(-6).join(', ')}`, 'dim']] : []),
    ...notices(map),
  ]
  const fixed = together(drawList(said, width))
  // A long line is not cut at the edge, so it takes more than one row.
  let used = isTerminal ? rowsOf(said, width).length : said.reduce((sum, [text, tone]) => sum + (tone === 'note' ? Math.ceil(text.length / width) : 1), 0)
  if (tiles.length > 0) {
    used += 4
    fixed.push(chips(tiles.map(([, tone, , { tile: [label, value], done, total }]) =>
      tile(label, value, total ? colorOf('checks') : tone === 'warn' ? SUN : INK, total ? done / total : undefined))))
  }
  // A short pane keeps what is happening and leaves the past out.
  const hasList = !isTerminal || rows >= 24
  const buttons = picker && hasList ? choices(map, hasLessons ? picker.lessons.count : null) : []
  if (buttons.length > 0) {
    // In an app the letters are narrower, and a button is almost two rows high.
    const wide = buttons.reduce((sum, [, label]) => sum + label.length + 5, 0)
    used += Math.ceil((wide * (isTerminal ? 1 : 0.85)) / width) * (isTerminal ? 1 : 1.7)
    fixed.push(chips(buttons.map(([key, label]) => chip(`area-${key}`, key === choice ? `▾ ${label}` : label, () => picker.pick(key), {
      color: key === LESSONS ? SUN : key === PROBLEMS ? CORAL : colorOf(key), isOn: key === choice,
    }))))
  }
  const isLessons = choice === LESSONS
  const list = !hasList || isLessons ? [] : choice === null ? history(map) : [...listOf(map, now, choice), ...(picker.extra ?? [])]
  /** What is under the map. `taken` is how many rows of the pane are used already. */
  const under = (taken) => {
    const part = (children) => Box({ flexDirection: 'column', overflowY: 'scroll', paddingRight: 1, children })
    if (isLessons && hasList) {
      const { rows: drawn } = picker.lessons
      return isTerminal && picker.canScrollPart ? [...fixed, part(drawn)] : [...fixed, ...drawn]
    }
    if (list.length === 0) return fixed
    // The rest of the pane must stay shorter than the pane, or nothing would scroll alone.
    if (isTerminal) {
      const free = rows - taken - used - 1
      return free < 3 || !picker?.canScrollPart ? [...fixed, ...results(list.slice(0, Math.max(3, Math.min(free, choice === null ? 5 : free))))]
        : [...fixed, part(results(list))]
    }
    if (choice === null) fixed.push(say('Last steps', { weight: 'bold' }))
    // Room for the edge of the card and for the buttons that turn the page. A step is a bit taller than a row.
    const size = rows > 0 ? Math.max(2, Math.floor((rows - taken - used - 5) / 1.15)) : 8
    if (choice === null || list.length <= size) return [...fixed, ...together(results(list.slice(0, size)))]
    const last = Math.ceil(list.length / size) - 1
    const page = Math.min(picker.page, last)
    const go = (key, label, to) => chip(key, label, () => picker.turn(to), { color: INK })
    return [
      ...fixed,
      ...together(results(list.slice(page * size, (page + 1) * size))),
      chips([
        ...(page > 0 ? [go('newer', 'Newer', page - 1)] : []),
        ...(page < last ? [go('older', 'Older', page + 1)] : []),
        say(`${page + 1} of ${last + 1}`, { color: colorOf('plan') }),
      ]),
    ]
  }

  if (!isTerminal && Svg) {
    const isShort = placement === 'inline'
    // As wide as the pane, and never so tall that what is under it is lost.
    const room = isShort ? WIDTH : Math.min(1240, Math.max(300, bodyColumns * CELL.width))
    // An open list needs its share too.
    const tallest = rows > 0 ? Math.max(300, rows * CELL.height * (choice === null ? 0.68 : 0.5)) : Infinity
    const drawn = picture(map, now, { silent, isShort, width: room })
    const wide = isShort ? 340 : Math.round(drawn.width * Math.min(1, tallest / usualHeight(room)))
    // With a height of its own the picture keeps its place while the next one loads.
    // Without it the pane got shorter for a moment, and scrolled back to its top.
    const height = Math.round((drawn.height * wide) / drawn.width)
    return column([framedPicture({ source: drawn.source, alt: describe(map), width: wide, height }), card(under(top.length + Math.ceil(height / CELL.height)))])
  }
  const size = rows >= 18 && ringSize(width, rows >= 38 ? 17 : 13)
  if (size) {
    const left = { text: ' '.repeat(Math.floor((width - size.columns) / 2)) }
    const drawn = [...ring(map, now, silent, size).map((row) => [left, ...row]), ...(rows >= 34 ? times(map, now, width) : [])]
    return column([card([...drawn.map((row) => written(elements, row)), ...under(top.length + drawn.length)])])
  }
  return column([card([written(elements, heading(describe(map).replace('Work map: ', ''), '', width)), ...under(top.length + 1)])])
}
