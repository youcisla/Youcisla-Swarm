// The map as one SVG: Claude in the middle of a circle, twelve areas of work on it in
// four groups, the path between the last steps, and a timeline of the current message.
// Flat shapes only, no shadow, gradient or filter, so that every app draws it at once.
// It holds numbers and fixed words only, never text from a call, and nothing in
// it moves by itself, so an idle map costs nothing.

import { NAMES, cellsOf, duration, lanesOf, movesOf, stateOf } from './draw.js'

// Drawn in real pixels, as wide as the room there is, so that text keeps its size.
export const WIDTH = 580
const NARROW = 460 // below this, the names of the groups stand above and below the circle
const WIDE = 940 // from here on, the timeline stands beside the map
const MAP = 580 // the width of the map when the timeline stands beside it
const EDGE = 14
const RING = 166 // the circle's radius at most, however wide the panel is
const LANE = 24

export const INK = '#fff6ea'
export const PANEL = '#21102e'
export const FAINT = '#a98fb8'
export const SOFT = '#d3c0de'
export const SUN = '#ffc21a'
export const CORAL = '#ff6a55'
export const PLUM = '#2b1237'
export const LINE = '#4a3060'

// Areas that belong together share a quarter of the circle, a color and a name.
// Clockwise from the left: first how to work, then the work, then whether it is right.
export const GROUPS = [
  { color: '#c8a8ff', areas: ['plan', 'skills', 'memory'], name: 'Guidance', about: 'How Claude should work' },
  { color: '#ff9fd0', areas: ['edit', 'shell', 'apps'], name: 'Changes', about: 'What Claude does' },
  { color: '#7be0b2', areas: ['checks', 'safety', 'hooks'], name: 'Proof', about: 'Whether it is right' },
  { color: '#8ecbff', areas: ['agents', 'web', 'read'], name: 'Finding out', about: 'What Claude looks up' },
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
 * Where everything goes. The names of the groups stand in the corners that a circle
 * leaves free. An area's name is above it in the upper half and under it in the lower
 * one, so that arrows, which stay inside the circle, never cross a name.
 */
function layoutOf(width) {
  const isNarrow = width < NARROW
  const total = width >= WIDE ? MAP : width
  const ring = Math.min(RING, total / 2 - 35)
  const size = Math.min(1, ring / RING)
  const hub = { x: total / 2, y: ring + (isNarrow ? 86 : 52), r: Math.max(42, 52 * size) }
  const height = 2 * hub.y
  const left = Math.max(EDGE, hub.x - 276)
  const spots = {}
  const groups = GROUPS.map((group, g) => {
    group.areas.forEach((area, i) => {
      const angle = ((195 + g * 90 + i * 30) * Math.PI) / 180
      spots[area] = { angle, size, x: hub.x + ring * Math.cos(angle), y: hub.y + ring * Math.sin(angle), isUp: Math.sin(angle) < 0 }
    })
    const [isLeft, isTop] = [g === 0 || g === 3, g < 2]
    return { ...group, g, anchor: isLeft ? 'start' : 'end', x: isLeft ? left : total - left, y: isTop ? 27 : height - 32 }
  })
  return { isNarrow, ring, hub, groups, spots, width: total, height }
}

/** The circle itself: a band for each group, and the group's name. */
function band({ name, about, color, areas, g, anchor, x, y }, { ring, hub, isNarrow }, cells) {
  const isUsed = areas.some((area) => cells[area].count > 0)
  const isActive = areas.some((area) => cells[area].isActive)
  const at = (degrees) => {
    const angle = (degrees * Math.PI) / 180
    return `${n(hub.x + ring * Math.cos(angle))} ${n(hub.y + ring * Math.sin(angle))}`
  }
  const arc = `<path d="M${at(189 + g * 90)}A${n(ring)} ${n(ring)} 0 0 1 ${at(261 + g * 90)}" fill="none" stroke="${color}" stroke-linecap="round"`
  return (
    `${arc} stroke-width="${n(ring * 0.17)}" opacity="${isActive ? 0.26 : isUsed ? 0.15 : 0.07}"/>` +
    text(x, y, name, { anchor, size: 16, fill: color, weight: 700 }) +
    text(x, y + 17, about, { anchor, size: isNarrow ? 11 : 12.5, fill: SOFT })
  )
}

/**
 * The control point of an arrow that bends towards Claude and never reaches the middle.
 * A move and the move back bend differently, and so do older moves, which keeps them apart.
 */
export function bendOf(a, b, age, hub, ring) {
  let turn = b.angle - a.angle
  if (turn > Math.PI + 0.01) turn -= 2 * Math.PI
  if (turn < -Math.PI + 0.01) turn += 2 * Math.PI
  const depth = Math.min(0.5, 0.2 + (Math.abs(turn) / Math.PI) * 0.6) - age * 0.025 - (turn < 0 ? 0.1 : 0)
  const middle = a.angle + turn / 2
  // The curve passes halfway between this point and the straight line.
  const pull = ring * (2 * (1 - depth) - Math.cos(turn / 2))
  return { x: hub.x + pull * Math.cos(middle), y: hub.y + pull * Math.sin(middle) }
}

function move([from, to], age, cells, { spots, hub, ring }) {
  const [a, b] = [spots[from], spots[to]]
  const control = bendOf(a, b, age, hub, ring)
  const leave = (place, area, gap) => {
    const long = Math.hypot(control.x - place.x, control.y - place.y)
    const share = (sizeOf(cells[area]) * place.size + gap) / long
    return { x: place.x + (control.x - place.x) * share, y: place.y + (control.y - place.y) * share }
  }
  const [start, foot, tip] = [leave(a, from, 5), leave(b, to, 13), leave(b, to, 4)]
  const [dx, dy] = [((tip.x - foot.x) / 9) * 5, ((tip.y - foot.y) / 9) * 5]
  const color = age === 0 ? SUN : INK
  return (
    `<g opacity="${[1, 0.5, 0.33, 0.2][age]}"><path d="M${n(start.x)} ${n(start.y)}Q${n(control.x)} ${n(control.y)} ${n(foot.x)} ${n(foot.y)}"` +
    ` fill="none" stroke="${color}" stroke-width="${age === 0 ? 3 : 2}" stroke-linecap="round"/>` +
    `<path d="M${n(tip.x)} ${n(tip.y)}L${n(foot.x - dy)} ${n(foot.y + dx)}L${n(foot.x + dy)} ${n(foot.y - dx)}Z" fill="${color}"/></g>`
  )
}

function spot(area, cell, longest, { x, y, isUp, size }) {
  const r = sizeOf(cell) * size
  const isUsed = cell.count > 0
  const scale = (r / 27) * 1.15
  let out = cell.isActive ? circle(x, y, r + 6, `fill="${SUN}" opacity=".25"`) : ''
  out += circle(x, y, r, cell.isActive ? `fill="${SUN}"` : isUsed ? `fill="${COLORS[area]}"` : `fill="${PANEL}" stroke="#5b4270"`)
  out +=
    `<path d="${ICONS[area]}" transform="translate(${n(x - 12 * scale)} ${n(y - 12 * scale)}) scale(${n(scale)})" fill="none"` +
    ` stroke="${isUsed || cell.isActive ? PLUM : FAINT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`
  if (cell.failed > 0) {
    const [bx, by] = [x + r * 0.8, y + (isUp ? r : -r) * 0.8]
    out += circle(bx, by, 9.5, `fill="${CORAL}" stroke="${PANEL}" stroke-width="2"`)
    out += text(bx, by + 4, cell.failed > 99 ? '99' : cell.failed, { size: 11, fill: PLUM, weight: 700 })
  }
  const extra = cell.running > 1 ? `×${cell.running}` : longest !== undefined ? duration(longest).split(' ')[0] : cell.count || ''
  const label = cell.note === 'not reported' ? `${NAMES[area]} ?` : `${NAMES[area]}${extra === '' ? '' : ` ${extra}`}`
  const look = cell.isActive ? { fill: SUN, weight: 700 } : isUsed ? { weight: 600 } : { fill: FAINT }
  const away = r + (cell.isActive ? 6 : 0)
  return out + text(x, isUp ? y - away - 6 : y + away + 15, label, { size: 12.5, ...look })
}

function center(map, now, title, { hub: { x, y, r } }) {
  const { state, time, isThinking } = stateOf(map, now, title)
  let out = circle(x, y, r, `fill="${isThinking ? SUN : '#3b2150'}" stroke="#4a3060" stroke-width="6"`)
  const percent = map.use?.percent
  if (percent != null) {
    const full = 2 * Math.PI * r
    out +=
      `<circle cx="${n(x)}" cy="${n(y)}" r="${n(r)}" fill="none" stroke="${percent >= 80 ? CORAL : '#c8a8ff'}" stroke-width="6" stroke-linecap="round"` +
      ` stroke-dasharray="${n((full * percent) / 100)} ${n(full)}" transform="rotate(-90 ${n(x)} ${n(y)})"/>`
  }
  const ink = isThinking ? PLUM : INK
  if (!time) return out + text(x, y + 6, state, { size: 17, weight: 700 })
  out += text(x, y - (percent == null ? 7 : 14), state, { size: 13, fill: ink, weight: 600 })
  out += text(x, y + (percent == null ? 14 : 7), time, { size: 18, fill: ink, weight: 700 })
  if (percent != null) out += text(x, y + 25, `context ${percent}%`, { size: 11, fill: ink })
  return out
}

/** Round times for the scale: about four, none too close to the end. */
export function ticks(length) {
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
  let body = layout.groups.map((group) => band(group, layout, cells)).join('')
  const path = movesOf(map.steps)
  path.forEach((one, i) => (body += move(one, path.length - 1 - i, cells, layout)))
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
