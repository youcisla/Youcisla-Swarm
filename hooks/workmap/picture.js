// The map as one SVG: Claude in the middle of four cards with three areas of work
// each, the path between the last steps, and a timeline of the current message.
// It holds numbers and fixed words only, never text from a call, and nothing in
// it moves by itself, so an idle map costs nothing.

import { NAMES, cellsOf, duration, lanesOf } from './draw.js'

// Drawn in real pixels, as wide as the room there is, so that text keeps its size.
export const WIDTH = 580
const NARROW = 460 // below this, one group under the other
const WIDE = 940 // from here on, the timeline stands beside the map
const MAP = 580 // the width of the map when the timeline stands beside it
const EDGE = 14
const CARD = 158
const BAND = 160
const HUB = 44
const LANE = 24

const INK = '#fff6ea'
const PANEL = '#21102e'
const FAINT = '#a98fb8'
const SOFT = '#d3c0de'
const SUN = '#ffc21a'
const CORAL = '#ff6a55'
const PLUM = '#2b1237'

// Areas that belong together share a card, a color and a name. `seat` is the
// card's column and row: read like a page, the cards tell how work goes.
const GROUPS = [
  { color: '#c8a8ff', areas: ['plan', 'skills', 'memory'], name: 'Guidance', about: 'How Claude should work', seat: [0, 0] },
  { color: '#ff9fd0', areas: ['edit', 'shell', 'apps'], name: 'Changes', about: 'What Claude does', seat: [0, 1] },
  { color: '#7be0b2', areas: ['checks', 'safety', 'hooks'], name: 'Proof', about: 'Whether it is right', seat: [1, 1] },
  { color: '#8ecbff', areas: ['read', 'web', 'agents'], name: 'Finding out', about: 'What Claude looks up', seat: [1, 0] },
]
const COLORS = Object.fromEntries(GROUPS.flatMap(({ color, areas }) => areas.map((area) => [area, color])))
export const colorOf = (area) => COLORS[area] ?? '#75588a'

// Line drawings on a 24 by 24 grid.
const ICONS = {
  plan: 'M4 6l1.5 1.5L8 5M4 12l1.5 1.5L8 11M4 18l1.5 1.5L8 17M12 6.5h8M12 12.5h8M12 18.5h8',
  skills: 'M12 3l2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4z',
  memory: 'M6 3h12v18l-6-5-6 5z',
  edit: 'M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19zM14 6.5l3.5 3.5',
  shell: 'M4 6l6 6-6 6M12 18h8',
  apps: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM17 14v6M14 17h6',
  checks: 'M4 13l5 5L20 6',
  safety: 'M12 3l8 3v6c0 5-3.5 7.5-8 9-4.5-1.5-8-4-8-9V6z',
  hooks: 'M14 3v11a4.5 4.5 0 1 1-9 0v-2l3 2.5M11 3h6',
  agents: 'M12 9a3 3 0 1 0-.01 0M5 21a3 3 0 1 0-.01 0M19 21a3 3 0 1 0-.01 0M12 9v3M12 12l-6 3M12 12l6 3',
  web: 'M12 3a9 9 0 1 0 .01 0M3 12h18M12 3c-5 5-5 13 0 18M12 3c5 5 5 13 0 18',
  read: 'M12 6C9.5 4 6 4 3 5v14c3-1 6.5-1 9 1 2.5-2 6-2 9-1V5c-3-1-6.5-1-9 1zM12 6v14',
}

// Even a "<1s" must be escaped: one stray "<" and the app draws nothing at all.
export const escape = (value) => String(value).replace(/[&<>"']/g, (c) => `&#${c.codePointAt(0)};`)

const n = (value) => String(Math.round(value * 10) / 10)

export const text = (x, y, value, { size = 12, fill = INK, weight = 400, anchor = 'middle' } = {}) =>
  `<text x="${n(x)}" y="${n(y)}" font-size="${size}" fill="${fill}" font-weight="${weight}" text-anchor="${anchor}">${escape(value)}</text>`

const circle = (x, y, r, more) => `<circle cx="${n(x)}" cy="${n(y)}" r="${n(r)}" ${more}/>`

const sizeOf = (cell) => (cell.isActive ? 24 : cell.count === 0 ? 13 : 18 + cell.level * 1.5)

/**
 * Where everything goes. With room, two cards lie above Claude and two below, and
 * each card keeps its names on the far side, so that arrows only cross empty space.
 */
function layoutOf(width) {
  const isNarrow = width < NARROW
  const total = width >= WIDE ? MAP : width
  const cardWidth = isNarrow ? total - 2 * EDGE : (total - 3 * EDGE) / 2
  const cards = GROUPS.map((group, g) => {
    const [column, row] = group.seat
    if (isNarrow) {
      const y = 108 + (row * 2 + column) * (120 + 10)
      return { ...group, x: EDGE, y, height: 120, titleY: y + 24, iconY: y + 65, isUp: false }
    }
    const x = EDGE + column * (cardWidth + EDGE)
    const y = row === 0 ? EDGE : EDGE + CARD + BAND
    return { ...group, x, y, height: CARD, titleY: row === 0 ? y + 26 : y + 125, iconY: row === 0 ? y + 122 : y + 36, isUp: row === 0 }
  })
  const spots = {}
  for (const { x, iconY, isUp, areas } of cards) {
    areas.forEach((area, i) => (spots[area] = { x: x + (cardWidth * (i + 0.5)) / 3, y: iconY, isUp }))
  }
  return {
    isNarrow, cards, cardWidth, spots, width: total,
    hub: isNarrow ? { x: EDGE + 44, y: 54 } : { x: total / 2, y: EDGE + CARD + BAND / 2 },
    height: isNarrow ? 108 + 4 * 130 + 4 : 2 * (EDGE + CARD) + BAND,
  }
}

function card({ name, about, color, areas, x, y, height, titleY }, { cardWidth, isNarrow }, cells) {
  const isUsed = areas.some((area) => cells[area].count > 0)
  const isActive = areas.some((area) => cells[area].isActive)
  const start = { anchor: 'start' }
  return (
    `<rect x="${n(x)}" y="${n(y)}" width="${n(cardWidth)}" height="${height}" rx="16" fill="${color}" fill-opacity="${isUsed ? 0.1 : 0.05}"` +
    ` stroke="${isActive ? SUN : color}" stroke-opacity="${isActive ? 0.8 : isUsed ? 0.45 : 0.2}" stroke-width="1.5"/>` +
    text(x + 16, titleY, name, { ...start, size: 16, fill: color, weight: 700 }) +
    (isNarrow
      ? text(x + cardWidth - 16, titleY, about, { size: 12, fill: SOFT, anchor: 'end' })
      : text(x + 16, titleY + 18, about, { ...start, size: 12.5, fill: SOFT }))
  )
}

/** The last moves of the main conversation from one area to the next, oldest first. */
function moves(steps) {
  const path = steps.filter((step) => step.isMain).map((step) => step.area).filter((area, i, all) => area !== all[i - 1])
  return path.slice(-5).flatMap((area, i, all) => (i === 0 ? [] : [[all[i - 1], area]]))
}

/** A line through these points with round corners. */
function rounded(points) {
  const kept = points.filter((p, i) => i === 0 || Math.hypot(p.x - points[i - 1].x, p.y - points[i - 1].y) > 0.5)
  let path = `M${n(kept[0].x)} ${n(kept[0].y)}`
  for (let i = 1; i < kept.length - 1; i++) {
    const [before, corner, after] = kept.slice(i - 1, i + 2)
    const towards = (p) => {
      const length = Math.hypot(p.x - corner.x, p.y - corner.y)
      const share = Math.min(10, length / 2) / length
      return `${n(corner.x + (p.x - corner.x) * share)} ${n(corner.y + (p.y - corner.y) * share)}`
    }
    path += `L${towards(before)}Q${n(corner.x)} ${n(corner.y)} ${towards(after)}`
  }
  return `${path}L${n(kept.at(-1).x)} ${n(kept.at(-1).y)}`
}

/**
 * An arrow through the band between the cards. It runs in a lane of its own next to
 * the cards and passes beside Claude, so it never crosses a name or the middle.
 */
function move([from, to], age, cells, { spots, hub }) {
  const [a, b] = [spots[from], spots[to]]
  // The push to one side keeps a move and the move back apart.
  const push = a.x < b.x ? -4 : 4
  const leave = (spot, area) => ({ x: spot.x + push, y: spot.y + (spot.isUp ? 1 : -1) * (sizeOf(cells[area]) + 4) })
  const lane = (spot) => hub.y + (spot.isUp ? -1 : 1) * (BAND / 2 - 9 - age * 6)
  const [start, tip] = [leave(a, from), leave(b, to)]
  const foot = { x: tip.x, y: tip.y + (b.isUp ? 8 : -8) }
  const isFree = (x) => Math.abs(x - hub.x) > HUB + 12
  const crossing = isFree(foot.x) ? foot.x : isFree(start.x) ? start.x : hub.x + (foot.x < hub.x ? -1 : 1) * (HUB + 14 + age * 6)
  const between = a.isUp === b.isUp ? [] : [{ x: crossing, y: lane(a) }, { x: crossing, y: lane(b) }]
  const path = rounded([start, { x: start.x, y: lane(a) }, ...between, { x: foot.x, y: lane(b) }, foot])
  const color = age === 0 ? SUN : INK
  return (
    `<g opacity="${[1, 0.5, 0.33, 0.2][age]}"><path d="${path}" fill="none" stroke="${color}"` +
    ` stroke-width="${age === 0 ? 3 : 2}" stroke-linecap="round"/>` +
    `<path d="M${n(tip.x)} ${n(tip.y)}L${n(foot.x - 5)} ${n(foot.y)}L${n(foot.x + 5)} ${n(foot.y)}Z" fill="${color}"/></g>`
  )
}

function spot(area, cell, longest, { x, y, isUp }) {
  const r = sizeOf(cell)
  const isUsed = cell.count > 0
  const scale = (r / 27) * 1.15
  let out = ''
  if (cell.isActive) out += circle(x, y, r + 5, `fill="${SUN}" opacity=".25"`)
  out += circle(x, y, r, cell.isActive ? `fill="${SUN}"` : isUsed ? `fill="${COLORS[area]}"` : `fill="none" stroke="#5b4270"`)
  out +=
    `<path d="${ICONS[area]}" transform="translate(${n(x - 12 * scale)} ${n(y - 12 * scale)}) scale(${n(scale)})" fill="none"` +
    ` stroke="${isUsed || cell.isActive ? PLUM : FAINT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`
  if (cell.failed > 0) {
    out += circle(x + r * 0.8, y - r * 0.8, 9.5, `fill="${CORAL}" stroke="${PANEL}" stroke-width="2"`)
    out += text(x + r * 0.8, y - r * 0.8 + 4, cell.failed > 99 ? '99' : cell.failed, { size: 11, fill: PLUM, weight: 700 })
  }
  const extra = cell.running > 1 ? `×${cell.running}` : longest !== undefined ? duration(longest).split(' ')[0] : cell.count || ''
  const label = cell.note === 'not reported' ? `${NAMES[area]} ?` : `${NAMES[area]}${extra === '' ? '' : ` ${extra}`}`
  const look = cell.isActive ? { fill: SUN, weight: 700 } : isUsed ? { weight: 600 } : { fill: FAINT }
  return out + text(x, isUp ? y - 36 : y + 41, label, { size: 12.5, ...look })
}

function center(map, now, title, { hub: { x, y }, isNarrow, width }) {
  const { since, until } = map.turn
  const isThinking = map.thinkingSince !== null && map.running.size === 0
  const isBusy = map.thinkingSince !== null || map.running.size > 0
  const state = title ?? (isBusy && map.stuck ? 'Stuck?' : isThinking ? 'Thinking' : isBusy ? 'Working' : since === null ? 'Ready' : 'Your turn')
  const r = isNarrow ? 34 : HUB
  let out = circle(x, y, r, `fill="${isThinking ? SUN : '#3b2150'}" stroke="#4a3060" stroke-width="6"`)
  const percent = map.use?.percent
  if (percent != null) {
    const full = 2 * Math.PI * r
    out +=
      `<circle cx="${n(x)}" cy="${n(y)}" r="${r}" fill="none" stroke="${percent >= 80 ? CORAL : '#c8a8ff'}" stroke-width="6" stroke-linecap="round"` +
      ` stroke-dasharray="${n((full * percent) / 100)} ${n(full)}" transform="rotate(-90 ${n(x)} ${n(y)})"/>`
  }
  const time = since === null ? '' : duration((isBusy ? now : (until ?? now)) - since)
  const ink = isThinking ? PLUM : INK
  if (isNarrow) {
    out += `<path d="${ICONS.skills}" transform="translate(${n(x - 14)} ${n(y - 14)}) scale(1.17)" fill="${ink}"/>`
    out += text(x + 50, y - (time ? 4 : -6), state, { size: 18, weight: 700, anchor: 'start' })
    if (time) out += text(x + 50, y + 18, time, { size: 15, fill: SOFT, anchor: 'start' })
    if (percent != null) out += text(width - EDGE - 6, y + 18, `context ${percent}%`, { size: 12, fill: SOFT, anchor: 'end' })
    return out
  }
  if (!time) return out + text(x, y + 6, state, { size: 17, weight: 700 })
  out += text(x, y - (percent == null ? 7 : 14), state, { size: 13, fill: ink, weight: 600 })
  out += text(x, y + (percent == null ? 14 : 7), time, { size: 18, fill: ink, weight: 700 })
  if (percent != null) out += text(x, y + 25, `context ${percent}%`, { size: 11, fill: ink })
  return out
}

/** Round times for the scale: about four, none too close to the end. */
function ticks(length) {
  const sizes = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 21600, 86400].map((s) => s * 1000)
  const size = sizes.find((one) => length / one <= 5) ?? length
  return Array.from({ length: Math.floor((length * 0.94) / size) }, (_, i) => (i + 1) * size)
}

/** What happened since the last message, in a card of its own. Its height is at least `least`. */
function timeline(map, now, left, top, width, least = 0) {
  const { lanes, from, to } = lanesOf(map, now)
  const start = left + 76
  const room = width - 76 - 16
  const first = top + 52
  // Steps side by side need more room than one row gives.
  const tallness = ({ rows }) => LANE + (rows - 1) * 5
  const height = lanes.reduce((sum, lane) => sum + tallness(lane), 0)
  const length = Math.max(1, to - from)
  const at = (time) => start + ((time - from) / length) * room
  const count = map.steps.filter((step) => !step.isPoint).length
  const failed = map.steps.filter((step) => step.isOk === false).length
  const title = map.thinkingSince !== null || map.running.size > 0 ? 'This message' : 'Last message'
  const whole = Math.max(least, 52 + height + 32)
  let out = `<rect x="${n(left)}" y="${n(top)}" width="${n(width)}" height="${n(whole)}" rx="16" fill="${INK}" fill-opacity=".04"/>`
  out += text(left + 16, top + 27, title, { size: 16, weight: 700, anchor: 'start' })
  out += text(left + width - 16, top + 27, `${count} ${count === 1 ? 'step' : 'steps'}${failed ? `, ${failed} failed` : ''}`,
    { size: 12.5, fill: failed ? CORAL : SOFT, anchor: 'end' })
  for (const tick of ticks(length)) {
    out += `<path d="M${n(at(from + tick))} ${n(first - 6)}v${n(height + 8)}" stroke="#4a3060"/>`
    out += text(at(from + tick), first + height + 18, duration(tick), { size: 11.5, fill: SOFT })
  }
  let y = first
  for (const lane of lanes) {
    const { area, bars, rows } = lane
    const inside = tallness(lane) - 9
    out += text(start - 10, y + inside / 2 + 5, NAMES[area], { anchor: 'end', size: 12.5 })
    out += `<path d="M${n(start)} ${n(y + 1 + inside / 2)}h${n(room)}" stroke="#38204a"/>`
    const tall = inside / rows
    // Failures come last and fill the lane, so that a short one is not lost among the others.
    for (const bar of [...bars].sort((a, b) => (a.isOk === false) - (b.isOk === false))) {
      const isFailed = bar.isOk === false
      const least = isFailed ? 6 : 3
      const x = Math.min(at(bar.from), start + room - least)
      const color = isFailed ? CORAL : bar.to === null ? SUN : area === 'think' ? '#75588a' : COLORS[area]
      out +=
        `<rect x="${n(x)}" y="${n(y + 1 + (isFailed ? 0 : bar.row * tall))}" width="${n(Math.max(least, at(bar.to ?? now) - x))}"` +
        ` height="${n(isFailed ? inside : tall - (rows > 1 ? 1 : 0))}" rx="${rows > 2 ? 1.5 : 2.5}" fill="${color}"/>`
    }
    y += tallness(lane)
  }
  return { body: out, height: whole }
}

/** About how tall the picture gets, so that it keeps its size as lanes appear. */
export const usualHeight = (width) => (width >= WIDE ? 500 : layoutOf(width).height + 270)

/** The whole picture. `isShort` leaves the timeline out, `title` replaces the word in the middle. */
export function picture(map, now, { silent = [], isShort = false, title, width = WIDTH } = {}) {
  const hasTimeline = !isShort && map.turn.since !== null
  const isWide = width >= WIDE && hasTimeline
  const layout = layoutOf(width)
  const cells = cellsOf(map, silent)
  const longest = {}
  for (const { area, since } of map.running.values()) longest[area] = Math.max(longest[area] ?? 0, now - since)
  let body = layout.cards.map((one) => card(one, layout, cells)).join('')
  if (!layout.isNarrow) {
    const path = moves(map.steps)
    path.forEach((one, i) => (body += move(one, path.length - 1 - i, cells, layout)))
  }
  for (const [area, place] of Object.entries(layout.spots)) body += spot(area, cells[area], longest[area], place)
  body += center(map, now, title, layout)
  let { height } = layout
  if (isWide) {
    const beside = timeline(map, now, layout.width, EDGE, width - layout.width - EDGE, height - 2 * EDGE)
    body += beside.body
    height = Math.max(height, beside.height + 2 * EDGE)
  } else if (hasTimeline) {
    const under = timeline(map, now, EDGE, height, layout.width - 2 * EDGE)
    body += under.body
    height += under.height + EDGE
  }
  const full = isWide ? width : layout.width
  return {
    height, width: full,
    source:
      `<svg xmlns="http://www.w3.org/2000/svg" width="${n(full)}" height="${n(height)}" viewBox="0 0 ${n(full)} ${n(height)}"` +
      ` font-family="system-ui, sans-serif"><rect width="${n(full)}" height="${n(height)}" rx="18" fill="${PANEL}"/>${body}</svg>`,
  }
}
