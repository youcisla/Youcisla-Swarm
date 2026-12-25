// How everything around the picture looks, in the colors of the picture: rows of colored
// text for a terminal, and cards, chips and rows for the apps. Pure functions.
//
// A terminal row is a list of pieces: { text, color, back, isBold }. Without colors the
// text alone must still say everything, so every state has a sign of its own.

import { NAMES, cellsOf, duration, lanesOf, movesOf, short, stateOf } from './draw.js'
import { CORAL, FAINT, GROUPS, INK, LINE, PANEL, PLUM, SOFT, SUN, bendOf, colorOf, ticks } from './picture.js'

const AMBER = '#ffb454'
const CARD = '#321a44'
const TONE = { now: '#ffc21a', warn: AMBER, note: AMBER, bad: '#ff6a55', dim: '#d3c0de', open: '#fff6ea' }

/** `share` of color `a`, the rest `b`. */
const mix = (a, b, share) =>
  '#' + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * share + parseInt(b.slice(i, i + 2), 16) * (1 - share)).toString(16).padStart(2, '0')).join('')

// Letters and pictures that take two columns.
const WIDE = /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6\u{1f300}-\u{1faff}\u{20000}-\u{3fffd}]/u
const columnsOf = (text) => Array.from(text).reduce((sum, letter) => sum + (WIDE.test(letter) ? 2 : 1), 0)
export const widthOf = (row) => row.reduce((sum, piece) => sum + columnsOf(piece.text), 0)

function cut(text, width) {
  if (columnsOf(text) <= width) return text
  let out = ''
  let used = 1
  for (const letter of text) {
    used += columnsOf(letter)
    if (used > width) break
    out += letter
  }
  return width < 1 ? '' : out + '…'
}

/** Makes a row exactly `width` columns wide. */
export function fit(row, width) {
  const out = []
  let left = width
  for (const piece of row) {
    const text = cut(piece.text, left)
    if (text) out.push({ ...piece, text })
    left -= columnsOf(text)
  }
  return left > 0 ? [...out, { text: ' '.repeat(left) }] : out
}

const apart = (left, right, width) => [...fit(left, width - widthOf(right)), ...right]

function wrap(text, width) {
  const indent = ' '.repeat(text.search(/\S|$/))
  const out = [indent]
  for (const word of text.trim().split(' ')) {
    const line = out.at(-1)
    if (line.trim() && columnsOf(`${line} ${word}`) > width) out.push(indent + word)
    else out[out.length - 1] = line.trim() ? `${line} ${word}` : line + word
  }
  return out
}

export const heading = (left, right, width, color = SOFT) => apart([{ text: left, color: INK, isBold: true }], [{ text: right, color }], width)

// The circle in a terminal: columns, rows and the radius in dots. A letter holds 2 by 4 dots.
const SIZES = [{ columns: 62, rows: 17, radius: 29 }, { columns: 46, rows: 13, radius: 20 }]
const DOT = 3 // half of what an area takes on the ring
export const COLUMNS = SIZES[1].columns
export const ringSize = (columns, rows) => SIZES.find((size) => columns >= size.columns && rows >= size.rows)

/**
 * The map for a terminal: a ring of dots with an arc for each group, a disc for each area
 * and the last moves across it. All rows are `size.columns` wide.
 */
export function ring(map, now, silent = [], size = SIZES[1]) {
  const { columns, rows, radius } = size
  const cells = cellsOf(map, silent)
  const { state, time, isBusy } = stateOf(map, now)
  const [cx, cy] = [columns, rows * 2]
  const grid = Array.from({ length: rows }, () => Array.from({ length: columns }, () => ({ bits: 0, color: null, letter: null })))
  const put = (x, y, color) => {
    const cell = grid[Math.floor(y / 4)]?.[Math.floor(x / 2)]
    if (!cell) return
    cell.bits |= [[1, 8], [2, 16], [4, 32], [64, 128]][Math.floor(y) % 4][Math.floor(x) % 2]
    cell.color = color
  }
  const write = (row, column, pieces) => {
    let x = column
    for (const { text, ...look } of pieces) for (const letter of text) Object.assign(grid[row]?.[x++] ?? {}, { letter, ...look })
  }

  const spots = {}
  GROUPS.forEach(({ areas, color, name }, g) => {
    areas.forEach((area, i) => {
      const angle = ((195 + g * 90 + i * 30) * Math.PI) / 180
      spots[area] = { angle, color, x: cx + radius * Math.cos(angle), y: cy + radius * Math.sin(angle) }
    })
    const share = areas.some((area) => cells[area].isActive) ? 0.9 : areas.some((area) => cells[area].count > 0) ? 0.65 : 0.35
    for (let degrees = 189 + g * 90; degrees <= 261 + g * 90; degrees += 0.7) {
      const angle = (degrees * Math.PI) / 180
      if (areas.some((area) => Math.abs(angle - spots[area].angle) * radius < DOT)) continue
      for (const r of [radius - 1, radius, radius + 1]) put(cx + r * Math.cos(angle), cy + r * Math.sin(angle), mix(color, PANEL, share))
    }
    const isLeft = g === 0 || g === 3
    write(g < 2 ? 0 : rows - 1, isLeft ? 0 : columns - name.length, [{ text: name, color, isBold: true }])
  })

  const path = movesOf(map.steps).slice(-2)
  path.forEach(([from, to], i) => {
    const age = path.length - 1 - i
    const [a, b] = [spots[from], spots[to]]
    const bend = bendOf(a, b, age, { x: cx, y: cy }, radius)
    const color = age === 0 ? SUN : mix(INK, PANEL, 0.35)
    let tip = null
    for (let t = 0; t <= 1; t += 0.01) {
      const [x, y] = ['x', 'y'].map((k) => a[k] * (1 - t) ** 2 + 2 * bend[k] * t * (1 - t) + b[k] * t ** 2)
      if ([a, b].some((end) => Math.hypot(x - end.x, y - end.y) < DOT + 3)) continue
      put(x, y, color)
      tip = [x, y]
    }
    if (tip) for (const [dx, dy] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) put(tip[0] + dx, tip[1] + dy, color)
  })

  for (const [area, { x, y, color }] of Object.entries(spots)) {
    const cell = cells[area]
    const isUsed = cell.count > 0
    const [row, column] = [Math.floor(y / 4), Math.round(x / 2)]
    if (isUsed || cell.isActive) write(row, column - 1, [{ text: '▐█▌', color: cell.isActive ? SUN : color }])
    else write(row, column, [{ text: '○', color: FAINT }])
    const isRight = x > cx
    // Outside the widest part of the ring in this row, so that no name breaks the circle.
    const high = Math.max(0, Math.min(Math.abs(row * 4 - cy), Math.abs(row * 4 + 4 - cy)))
    const out = Math.ceil(Math.sqrt((radius + 1.5) ** 2 - high ** 2) / 2) + 2
    const from = isRight ? columns / 2 + out : columns / 2 - out - 1
    const room = isRight ? columns - from : from + 1
    const look = cell.isActive ? { color: PLUM, back: SUN, isBold: true } : { color: isUsed ? color : FAINT }
    const count = cell.running > 1 ? ` ×${cell.running}` : isUsed ? ` ${short(cell.count)}` : cell.note === 'not reported' ? ' ?' : ''
    const wrong = cell.failed > 0 ? [{ text: ` ✗${Math.min(99, cell.failed)}`, color: CORAL, isBold: true }] : []
    const name = { text: `${cell.isActive ? '▸ ' : ''}${NAMES[area]}`, ...look }
    const label = [name, { text: count, ...look, ...(cell.isActive ? {} : { color: INK }) }, ...wrong]
    // With little room the failures matter more than the count.
    const pieces = widthOf(label) <= room ? label : [name, ...wrong]
    write(row, isRight ? from : Math.max(0, from + 1 - widthOf(pieces)), pieces)
  }

  const percent = map.use?.percent
  const middle = [
    { text: state, color: isBusy ? SUN : INK, isBold: true },
    ...(time ? [{ text: time, color: isBusy ? SUN : INK }] : []),
    ...(percent == null ? [] : [{ text: `context ${percent}%`, color: percent >= 80 ? CORAL : SOFT }]),
  ]
  middle.forEach((piece, i) => {
    const text = ` ${piece.text} `
    write(Math.floor(rows / 2) - Math.floor(middle.length / 2) + i, Math.round((columns - text.length) / 2), [{ ...piece, text }])
  })
  return grid.map((line) => join(line.map(({ bits, letter, color, back, isBold }) =>
    letter === null ? { text: bits ? String.fromCodePoint(0x2800 + bits) : ' ', color: bits ? color : undefined } : { text: letter, color, back, isBold })))
}

/** Neighbors that look the same become one piece, which keeps a drawing small. */
function join(pieces) {
  const out = []
  for (const piece of pieces) {
    const last = out.at(-1)
    if (last && last.back === piece.back && !last.isBold === !piece.isBold && (last.color === piece.color || (!piece.text.trim() && !piece.back))) last.text += piece.text
    else out.push({ ...piece })
  }
  return out
}

/** One lane of a time line: `spans` are [from, to, piece] on a track `room` columns long, later ones on top. */
export function lane(name, color, spans, { from, to, room }, after = '') {
  const at = (time) => Math.min(room - 1, Math.max(0, Math.floor(((time - from) / Math.max(1, to - from)) * room)))
  const row = Array.from({ length: room }, () => ({ text: '─', color: LINE }))
  for (const [start, end, piece] of spans) row.fill(piece, at(start), Math.max(at(start), at(end) - 1) + 1)
  return [{ text: name.padEnd(8), color }, ...join(row), { text: after, color: SOFT }]
}

/** How a step looks on a lane. Without colors a failure still stands out. */
export const busy = (step, now) =>
  [step.from, step.to ?? now, step.isOk === false ? { text: '✗', color: CORAL } : { text: '█', color: step.to === null ? SUN : (step.area === 'think' ? '#8f72a6' : colorOf(step.area)) }]

/** What happened when, one lane for each area, with a scale under it. */
export function times(map, now, width) {
  if (map.turn.since === null) return []
  const { lanes, from, to } = lanesOf(map, now)
  if (lanes.length === 0) return []
  const room = Math.max(10, width - 16)
  const length = Math.max(1, to - from)
  const at = (time) => Math.min(room - 1, Math.max(0, Math.floor(((time - from) / length) * room)))
  const count = map.steps.filter((step) => !step.isPoint).length
  const failed = map.steps.filter((step) => step.isOk === false).length
  const isBusy = map.thinkingSince !== null || map.running.size > 0
  const scale = Array(room).fill(' ')
  let free = 0
  for (const tick of ticks(length)) {
    const word = duration(tick).split(' ')[0]
    const start = at(from + tick)
    if (start < free || start + word.length > room) continue
    scale.splice(start, word.length, ...word)
    free = start + word.length + 1
  }
  return [
    heading(isBusy ? 'This message' : 'Last message', `${count} ${count === 1 ? 'step' : 'steps'}${failed ? `, ${failed} failed` : ''}`, width, failed ? CORAL : SOFT),
    ...lanes.map(({ area, bars }) => {
      const total = bars.reduce((sum, bar) => sum + (bar.to ?? now) - bar.from, 0)
      // Failures come last, so that a short one is not lost among the others.
      const spans = bars.toSorted((a, b) => (a.isOk === false) - (b.isOk === false)).map((bar) => busy({ ...bar, area }, now))
      return lane(NAMES[area], area === 'think' ? '#8f72a6' : colorOf(area), spans, { from, to, room }, duration(total).padStart(width - 8 - room))
    }),
    ...(scale.some((letter) => letter !== ' ') ? [[{ text: ' '.repeat(8) + scale.join(''), color: FAINT }]] : []),
  ]
}

const gauge = (done, total, width) => {
  const full = Math.round((done / Math.max(1, total)) * width)
  return [{ text: '█'.repeat(full), color: colorOf('checks') }, { text: '░'.repeat(width - full), color: LINE }]
}

const BAR = 8
const longestOf = (list) => Math.max(1, ...list.map(([, , , more]) => more?.ms ?? 0))

/** Lines from draw.js, [text, tone, id, more], as terminal rows. A step gets columns. */
export function rowsOf(list, width, longest = longestOf(list)) {
  return list.flatMap(([text, tone, , more]) => {
    const color = TONE[tone] ?? INK
    if (more?.area) {
      const { mark, area, label, ms } = more
      const isLit = tone === 'now'
      const share = ms === undefined || width < 56 ? '' : '▬'.repeat(Math.max(1, Math.round((ms / longest) * BAR)))
      return [apart(
        [{ text: `${mark} `, color: mark === '✓' ? colorOf('checks') : color, isBold: true }, { text: NAMES[area].padEnd(8), color: isLit || tone === 'bad' ? color : colorOf(area) }, { text: label, color: isLit ? SUN : INK }],
        [{ text: share ? `  ${share.padEnd(BAR)}` : '', color: tone === 'bad' ? CORAL : mix(colorOf(area), PANEL, 0.7) }, { text: ms === undefined ? '' : ` ${duration(ms).padStart(7)}`, color: SOFT }],
        width,
      )]
    }
    if (more?.total) return [apart([{ text, color }], width < 40 ? [] : [{ text: ' ' }, ...gauge(more.done, more.total, 12)], width)]
    return wrap(text, width).map((line) => fit([{ text: line, color, isBold: tone === 'now' }], width))
  })
}

/** Rows on the panel's own color, `width` columns wide with an empty one at each side. */
export const framed = (rows, width) =>
  [[], ...rows, []].map((row) => [{ text: ' ' }, ...fit(row, width - 2), { text: ' ' }].map((piece) => ({ ...piece, back: piece.back ?? PANEL })))

/** One row for Claude Code's own terminal. */
export const written = ({ Box, Text }, row) =>
  Box({
    flexDirection: 'row',
    children: row.map(({ text, color, back, isBold }) =>
      Text({ ...(color ? { color } : {}), ...(back ? { backgroundColor: back } : {}), ...(isBold ? { bold: true } : {}), children: [text] })),
  })

/**
 * The pieces of the pane around the picture. They carry their own colors, because they
 * stand on the panel's color in a light theme too.
 */
export function kit({ Box, Text, Button, Svg }, isTerminal) {
  const say = (text, look = {}) => Text({ color: INK, wrap: 'truncate', ...look, children: [text] })
  const card = (children) =>
    Box({
      flexDirection: 'column', backgroundColor: PANEL, children,
      ...(isTerminal ? { paddingX: 1 } : { borderStyle: 'round', borderColor: PANEL, paddingX: 1.5, paddingY: 0.7, rowGap: 0.5, marginTop: 0.5 }),
    })
  /** A button in the panel's colors. An app that draws no card shows the label. */
  const chip = (key, label, onPress, { color = SOFT, isOn = false } = {}) =>
    Button({
      key, label, plain: true, onPress,
      children: [Box({
        key: `chip-${key}`, paddingX: 1, backgroundColor: isOn ? color : CARD, hover: { backgroundColor: isOn ? color : LINE },
        ...(isTerminal ? {} : { borderStyle: 'round', borderColor: isOn ? color : mix(color, PANEL, 0.4) }),
        children: [say(label, { color: isOn ? PLUM : color, weight: 'semibold' })],
      })],
    })
  const chips = (children) => Box({ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: 1, ...(isTerminal ? {} : { rowGap: 0.3 }), children })
  const track = (share, color, width) =>
    Box({ width, height: 0.3, flexShrink: 0, backgroundColor: LINE, children: [Box({ width: `${Math.max(3, Math.round(share * 100))}%`, height: 0.3, backgroundColor: color, children: [] })] })
  /** One number with a word above it, and how far it is if `share` says so. */
  const tile = (label, value, color, share) =>
    Box({
      flexDirection: 'column', flexGrow: 1, backgroundColor: CARD, borderStyle: 'round', borderColor: CARD, paddingX: 1,
      children: [say(label, { color: SOFT, size: 'caption' }), say(value, { color, size: 'heading', weight: 'bold' }), ...(share === undefined ? [] : [track(share, color, '100%')])],
    })
  /** A line from draw.js in an app: a step gets its color, a bar and its time. */
  const line = ([text, tone, , more], longest) => {
    const color = TONE[tone] ?? INK
    if (/^ /.test(text)) return Box({ paddingLeft: 4, children: [line([text.trim(), tone], longest)] })
    if (!more?.area) return say(text, { color, ...(tone === 'note' || tone === 'open' ? { wrap: 'wrap' } : {}), ...(tone === 'now' ? { weight: 'semibold' } : {}) })
    const { mark, area, label, ms } = more
    const isLit = tone === 'now'
    const own = isLit || tone === 'bad' ? color : colorOf(area)
    return Box({
      flexDirection: 'row', columnGap: 1, alignItems: 'center', paddingX: 1, ...(isLit ? { backgroundColor: LINE } : tone === 'bad' ? { backgroundColor: mix(CORAL, PANEL, 0.18) } : {}),
      children: [
        Box({ width: 2, flexShrink: 0, children: [say(mark, { color: mark === '✓' ? colorOf('checks') : color, weight: 'bold' })] }),
        Box({ width: 8, flexShrink: 0, children: [say(NAMES[area], { color: own, weight: 'semibold' })] }),
        Box({ flexGrow: 1, flexShrink: 1, minWidth: 0, children: [say(label, isLit ? { color: SUN } : {})] }),
        ...(ms === undefined ? [] : [
          track(ms / longest, own, 8),
          Box({ width: 7, flexShrink: 0, justifyContent: 'flex-end', children: [say(duration(ms), { color: SOFT, tabular: true })] }),
        ]),
      ],
    })
  }
  /** Each entry as one element. */
  const list = (entries, width) => {
    const longest = longestOf(entries)
    return entries.map((entry) => (isTerminal
      ? Box({ flexDirection: 'column', children: rowsOf([entry], width, longest).map((row) => written({ Box, Text }, row)) })
      : line(entry, longest)))
  }
  /** The picture in the middle of the panel, also when it is less wide. */
  const framedPicture = (picture) => Box({ justifyContent: 'center', backgroundColor: PANEL, borderStyle: 'round', borderColor: PANEL, children: [Svg(picture)] })
  return { say, card, chip, chips, tile, list, framedPicture }
}
