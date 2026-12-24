// The map as one SVG: Claude in the middle of a tilted disc, twelve areas of work
// standing on it in four groups, the path between the last steps, and a timeline
// of the current message.
// It holds numbers and fixed words only, never text from a call, and nothing in
// it moves by itself, so an idle map costs nothing.

import { NAMES, cellsOf, duration, lanesOf } from './draw.js'

// Drawn in real pixels, as wide as the room there is, so that text keeps its size.
export const WIDTH = 580
const NARROW = 460 // below this, a rounder disc with smaller names and no arrows
const WIDE = 940 // from here on, the timeline stands beside the map
const MAP = 580 // the width of the map when the timeline stands beside it
const EDGE = 14
const DISC = 280 // half the disc's width at most, however wide the panel is
const HUB = 44
const FLAT = 0.78 // how flat a circle lying on the disc looks
const LANE = 24

const INK = '#fff6ea'
const PANEL = '#21102e'
const FAINT = '#a98fb8'
const SOFT = '#d3c0de'
const SUN = '#ffc21a'
const CORAL = '#ff6a55'
const PLUM = '#2b1237'

// Areas that belong together share a quarter of the disc, a color and a name. `seat`
// is the quarter's column and row: read like a page, they tell how work goes.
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
const heightOf = (cell) => (cell.isActive ? 14 : cell.count === 0 ? 3 : 5 + cell.level * 2)

/**
 * Where everything goes. The areas stand in a ring, and the names of the groups in
 * the corners that a disc leaves free. An area's name is on the outer side of it, so
 * that arrows, which stay inside the ring, only cross empty space.
 */
function layoutOf(width) {
  const isNarrow = width < NARROW
  const total = width >= WIDE ? MAP : width
  const half = Math.min(DISC, total / 2 - 8)
  const disc = { rx: half, ry: isNarrow ? 178 : 197, thick: 12 }
  const ring = isNarrow ? { rx: half - 65, ry: 126 } : { rx: half - 80, ry: 141 }
  const hub = { x: total / 2, y: isNarrow ? 224 : 222 }
  const height = 2 * hub.y + (isNarrow ? 12 : 4)
  const left = Math.max(EDGE, hub.x - DISC - 6)
  const angles = isNarrow ? [14, 43, 70] : [15, 45, 75]
  const spots = {}
  const groups = GROUPS.map((group) => {
    const [column, row] = group.seat
    const [right, down] = [column === 0 ? -1 : 1, row === 0 ? -1 : 1]
    group.areas.forEach((area, i) => {
      const slot = column === 0 ? i : 2 - i // from left to right in each quarter
      const angle = (angles[slot] * Math.PI) / 180
      spots[area] = {
        x: hub.x + right * ring.rx * Math.cos(angle), y: hub.y + down * ring.ry * Math.sin(angle),
        angle: Math.atan2(down * Math.sin(angle), right * Math.cos(angle)), side: slot === 2 ? 0 : right, down, size: isNarrow ? 0.85 : 1,
      }
    })
    return { ...group, right, down, x: column === 0 ? left : total - left, y: row === 0 ? 26 : height - 30 }
  })
  return { isNarrow, disc, ring, hub, groups, spots, width: total, height }
}

/** The disc itself: its edge, its floor and a quarter for each group. */
function floor({ disc: { rx, ry, thick }, hub, groups, isNarrow }, cells) {
  const oval = (y, fill) => `<ellipse cx="${n(hub.x)}" cy="${n(y)}" rx="${n(rx)}" ry="${n(ry)}" fill="${fill}"/>`
  let out = oval(hub.y + thick, '#120719') + oval(hub.y, '#2b1639')
  for (const { name, about, color, areas, right, down, x, y } of groups) {
    const isUsed = areas.some((area) => cells[area].count > 0)
    const isActive = areas.some((area) => cells[area].isActive)
    // A quarter ring, a little away from its neighbors.
    const at = (share, along, across) => `${n(hub.x + right * (rx * share * along + 3))} ${n(hub.y + down * (ry * share * across + 3))}`
    const arc = (share, isBack) => `A${n(rx * share)} ${n(ry * share)} 0 0 ${(right * down > 0) !== isBack ? 1 : 0}`
    out +=
      `<path d="M${at(0.96, 1, 0)}${arc(0.96, false)} ${at(0.96, 0, 1)}L${at(0.36, 0, 1)}${arc(0.36, true)} ${at(0.36, 1, 0)}Z"` +
      ` fill="${color}" fill-opacity="${isUsed ? 0.13 : 0.06}" stroke="${isActive ? SUN : color}"` +
      ` stroke-opacity="${isActive ? 0.8 : isUsed ? 0.5 : 0.2}" stroke-width="1.5" stroke-linejoin="round"/>`
    const anchor = right < 0 ? 'start' : 'end'
    out += text(x, y, name, { anchor, size: 16, fill: color, weight: 700 })
    out += text(x, y + 17, about, { anchor, size: isNarrow ? 11 : 12.5, fill: SOFT })
  }
  return out
}

/** The last moves of the main conversation from one area to the next, oldest first. */
function moves(steps) {
  const path = steps.filter((step) => step.isMain).map((step) => step.area).filter((area, i, all) => area !== all[i - 1])
  return path.slice(-5).flatMap((area, i, all) => (i === 0 ? [] : [[all[i - 1], area]]))
}

/**
 * An arrow that leaves the ring, turns around Claude the short way and comes back out.
 * How far it goes in depends on the way it turns, which keeps a move and the move
 * back apart, and on its age.
 */
function move([from, to], age, cells, { spots, hub, ring }) {
  const [a, b] = [spots[from], spots[to]]
  let turn = b.angle - a.angle
  if (turn > Math.PI) turn -= 2 * Math.PI
  if (turn <= -Math.PI) turn += 2 * Math.PI
  const depth = Math.min(0.5, 0.22 + (Math.abs(turn) / Math.PI) * 0.6) - age * 0.025 - (turn < 0 ? 0.12 : 0)
  // The angle on the ring itself, which is not the angle on the screen: the ring is flat.
  const points = Array.from({ length: 41 }, (_, i) => {
    const share = 1 - depth * Math.sin((Math.PI * i) / 40) ** 0.7
    const angle = a.angle + (turn * i) / 40
    return { x: hub.x + ring.rx * share * Math.cos(angle), y: hub.y + ring.ry * share * Math.sin(angle) }
  })
  const isOutside = (point, place, area, gap) =>
    Math.hypot(point.x - place.x, point.y - place.y + heightOf(cells[area]) / 2) > sizeOf(cells[area]) + gap
  const tip = points.filter((point) => isOutside(point, b, to, 4)).at(-1)
  const line = points.filter((point) => isOutside(point, a, from, 4) && isOutside(point, b, to, 12))
  const foot = line.at(-1)
  const long = Math.hypot(tip.x - foot.x, tip.y - foot.y) || 1
  const [dx, dy] = [((tip.x - foot.x) / long) * 5, ((tip.y - foot.y) / long) * 5]
  const color = age === 0 ? SUN : INK
  return (
    `<g opacity="${[1, 0.5, 0.33, 0.2][age]}"><path d="M${line.map(({ x, y }) => `${n(x)} ${n(y)}`).join('L')}" fill="none" stroke="${color}"` +
    ` stroke-width="${age === 0 ? 3 : 2}" stroke-linecap="round" stroke-linejoin="round"/>` +
    `<path d="M${n(tip.x)} ${n(tip.y)}L${n(foot.x - dy)} ${n(foot.y + dx)}L${n(foot.x + dy)} ${n(foot.y - dx)}Z" fill="${color}"/></g>`
  )
}

/** One area as a pillar on the disc: the more it is used, the wider and taller. */
function spot(area, cell, longest, { x, y, side, down, size }) {
  const r = sizeOf(cell) * size
  const isUsed = cell.count > 0
  const tall = heightOf(cell)
  const top = y - tall
  const color = cell.isActive ? SUN : isUsed ? COLORS[area] : '#3b2150'
  const oval = (cy, rx, more) => `<ellipse cx="${n(x)}" cy="${n(cy)}" rx="${n(rx)}" ry="${n(rx * FLAT)}" ${more}/>`
  const wall = `M${n(x - r)} ${n(top)}V${n(y)}A${n(r)} ${n(r * FLAT)} 0 0 0 ${n(x + r)} ${n(y)}V${n(top)}Z`
  let out = oval(y + 3, r + (cell.isActive ? 9 : 4), cell.isActive ? `fill="${SUN}" opacity=".28"` : 'fill="#120719" opacity=".5"')
  out += `<path d="${wall}" fill="${color}"/><path d="${wall}" fill="${PLUM}" opacity=".45"/>`
  out += oval(top, r, isUsed || cell.isActive ? `fill="${color}"` : `fill="${color}" stroke="#5b4270"`)
  const scale = (r / 27) * 1.05
  out +=
    `<path d="${ICONS[area]}" transform="translate(${n(x - 12 * scale)} ${n(top - 12 * scale * 0.9)}) scale(${n(scale)} ${n(scale * 0.9)})" fill="none"` +
    ` stroke="${isUsed || cell.isActive ? PLUM : FAINT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`
  if (cell.failed > 0) {
    const [bx, by] = [x + r * 0.8, top - r * 0.7]
    out += circle(bx, by, 9.5, `fill="${CORAL}" stroke="${PANEL}" stroke-width="2"`)
    out += text(bx, by + 4, cell.failed > 99 ? '99' : cell.failed, { size: 11, fill: PLUM, weight: 700 })
  }
  const extra = cell.running > 1 ? `×${cell.running}` : longest !== undefined ? duration(longest).split(' ')[0] : cell.count || ''
  const name = cell.note === 'not reported' ? `${NAMES[area]} ?` : NAMES[area]
  const look = { size: 12.5, ...(cell.isActive ? { fill: SUN, weight: 700 } : isUsed ? { weight: 600 } : { fill: FAINT }) }
  if (side === 0) {
    return out + text(x, down < 0 ? top - r * FLAT - 9 : y + r * FLAT + 17, `${name}${extra === '' ? '' : ` ${extra}`}`, look)
  }
  const beside = { ...look, anchor: side < 0 ? 'end' : 'start' }
  const middle = y - tall / 2 + 4
  if (extra === '') return out + text(x + side * (r + 8), middle, name, beside)
  return out + text(x + side * (r + 8), middle - 7, name, beside) + text(x + side * (r + 8), middle + 8, extra, beside)
}

function center(map, now, title, { hub: { x, y } }) {
  const { since, until } = map.turn
  const isThinking = map.thinkingSince !== null && map.running.size === 0
  const isBusy = map.thinkingSince !== null || map.running.size > 0
  const state = title ?? (isBusy && map.stuck ? 'Stuck?' : isThinking ? 'Thinking' : isBusy ? 'Working' : since === null ? 'Ready' : 'Your turn')
  const r = HUB
  let out = `<ellipse cx="${n(x)}" cy="${n(y + 10)}" rx="${r + 6}" ry="${r}" fill="#120719" opacity=".7"/>`
  out += circle(x, y, r, `fill="${isThinking ? SUN : '#3b2150'}" stroke="#4a3060" stroke-width="6"`)
  const percent = map.use?.percent
  if (percent != null) {
    const full = 2 * Math.PI * r
    out +=
      `<circle cx="${n(x)}" cy="${n(y)}" r="${r}" fill="none" stroke="${percent >= 80 ? CORAL : '#c8a8ff'}" stroke-width="6" stroke-linecap="round"` +
      ` stroke-dasharray="${n((full * percent) / 100)} ${n(full)}" transform="rotate(-90 ${n(x)} ${n(y)})"/>`
  }
  const time = since === null ? '' : duration((isBusy ? now : (until ?? now)) - since)
  const ink = isThinking ? PLUM : INK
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
  let body = floor(layout, cells)
  if (!layout.isNarrow) {
    const path = moves(map.steps)
    path.forEach((one, i) => (body += move(one, path.length - 1 - i, cells, layout)))
  }
  // From the back to the front, so that a pillar stands before the ones behind it.
  for (const [area, place] of Object.entries(layout.spots).sort((a, b) => a[1].y - b[1].y)) body += spot(area, cells[area], longest[area], place)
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
