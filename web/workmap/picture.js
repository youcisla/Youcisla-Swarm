// The map as one SVG: Claude in the middle, twelve areas of work around it, the
// path between the last steps, and a timeline of the current message under it.
// It holds numbers and fixed words only, never text from a call, and nothing in
// it moves by itself, so an idle map costs nothing.

import { NAMES, cellsOf, duration, lanesOf } from './draw.js'

export const WIDTH = 536
const MIDDLE = { x: 268, y: 226 }
const RING = { x: 184, y: 152 }
const MAP_HEIGHT = 474
// The height with eight lanes, to size the picture by, so that it keeps its size as lanes appear.
export const USUAL_HEIGHT = 744
const LANE = 21
const BARS = { x: 88, width: 428 }

const INK = '#fff6ea'
const PANEL = '#21102e'
const FAINT = '#a98fb8'
const SUN = '#ffc21a'
const CORAL = '#ff6a55'
const PLUM = '#2b1237'

// Areas that belong together sit together and share a color and a name.
// `arc` is the line outside them: its two radii, and half its angle.
const GROUPS = [
  { color: '#c8a8ff', areas: ['plan', 'skills', 'memory'], name: 'Guidance', about: 'how to work', arc: [260, 192, 27] },
  { color: '#ff9fd0', areas: ['edit', 'shell', 'apps'], name: 'Changes', about: 'what it does', arc: [236, 260, 26] },
  { color: '#7be0b2', areas: ['checks', 'safety', 'hooks'], name: 'Proof', about: 'is it right', arc: [320, 218, 25] },
  { color: '#8ecbff', areas: ['agents', 'web', 'read'], name: 'Finding out', about: 'what it learns', arc: [236, 260, 26] },
]

const SPOTS = Object.fromEntries(
  GROUPS.flatMap(({ color, areas }, g) =>
    areas.map((area, i) => {
      const angle = ((g * 90 - 120 + i * 30) * Math.PI) / 180
      return [area, { color, x: MIDDLE.x + RING.x * Math.cos(angle), y: MIDDLE.y + RING.y * Math.sin(angle) }]
    }),
  ),
)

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

const sizeOf = (cell) => (cell.isActive ? 27 : cell.count === 0 ? 17 : 19 + cell.level * 2)

/** The name of a group and what it is for, along an arc outside its areas. */
function group({ name, about, color, areas, arc: [rx, ry, half] }, g, cells) {
  const at = (degrees) => {
    const angle = (degrees * Math.PI) / 180
    return `${n(MIDDLE.x + rx * Math.cos(angle))} ${n(MIDDLE.y + ry * Math.sin(angle))}`
  }
  const middle = g * 90 - 90
  // Top and bottom read across, the sides along the edge.
  const [x, y, turn] = [
    [MIDDLE.x, MIDDLE.y - ry - 9, 0], [MIDDLE.x + rx + 8, MIDDLE.y, 90],
    [MIDDLE.x, MIDDLE.y + ry + 18, 0], [MIDDLE.x - rx - 8, MIDDLE.y, -90],
  ][g]
  const isUsed = areas.some((area) => cells[area].count > 0)
  return (
    `<path d="M${at(middle - half)}A${rx} ${ry} 0 0 1 ${at(middle + half)}" fill="none" stroke="${color}" stroke-width="3"` +
    ` stroke-linecap="round" opacity="${isUsed ? 0.9 : 0.4}"/>` +
    `<text transform="translate(${n(x)} ${n(y)}) rotate(${turn})" text-anchor="middle" font-size="14" font-weight="700" fill="${color}">` +
    `${name}<tspan font-size="11.5" font-weight="400" fill="${FAINT}" dx="7">${about}</tspan></text>`
  )
}

/** The last moves of the main conversation from one area to the next, oldest first. */
function moves(steps) {
  const path = steps.filter((step) => step.isMain).map((step) => step.area).filter((area, i, all) => area !== all[i - 1])
  return path.slice(-6).flatMap((area, i, all) => (i === 0 ? [] : [[all[i - 1], area]]))
}

/** A curve bent towards the middle, with an arrow where it arrives. */
function move([from, to], age, cells) {
  const [a, b] = [SPOTS[from], SPOTS[to]]
  // The push to one side keeps a move and the move back apart.
  const bend = {
    x: MIDDLE.x + ((a.x + b.x) / 2 - MIDDLE.x) * 0.5 - (b.y - a.y) * 0.14,
    y: MIDDLE.y + ((a.y + b.y) / 2 - MIDDLE.y) * 0.5 + (b.x - a.x) * 0.14,
  }
  const towards = (spot, gap) => {
    const length = Math.hypot(bend.x - spot.x, bend.y - spot.y)
    return { x: spot.x + ((bend.x - spot.x) / length) * gap, y: spot.y + ((bend.y - spot.y) / length) * gap }
  }
  const start = towards(a, sizeOf(cells[from]) + 3)
  const end = towards(b, sizeOf(cells[to]) + 11)
  const tip = towards(b, sizeOf(cells[to]) + 3)
  const [dx, dy] = [(tip.x - end.x) / 8, (tip.y - end.y) / 8]
  const color = age === 0 ? SUN : INK
  return (
    `<g opacity="${[1, 0.55, 0.4, 0.28, 0.18][age]}"><path d="M${n(start.x)} ${n(start.y)}Q${n(bend.x)} ${n(bend.y)} ${n(end.x)} ${n(end.y)}"` +
    ` fill="none" stroke="${color}" stroke-width="${age === 0 ? 3 : 2}" stroke-linecap="round"/>` +
    `<path d="M${n(tip.x)} ${n(tip.y)}L${n(end.x - dy * 4.5)} ${n(end.y + dx * 4.5)}L${n(end.x + dy * 4.5)} ${n(end.y - dx * 4.5)}Z" fill="${color}"/></g>`
  )
}

function spot(area, cell, longest) {
  const { x, y, color } = SPOTS[area]
  const r = sizeOf(cell)
  const isUsed = cell.count > 0
  const scale = (r / 27) * 1.15
  let out = ''
  if (cell.isActive) out += circle(x, y, r + 6, `fill="${SUN}" opacity=".25"`)
  out += circle(x, y, r, cell.isActive ? `fill="${SUN}"` : isUsed ? `fill="${color}"` : `fill="#2f1a40" stroke="#5b4270"`)
  out +=
    `<path d="${ICONS[area]}" transform="translate(${n(x - 12 * scale)} ${n(y - 12 * scale)}) scale(${n(scale)})" fill="none"` +
    ` stroke="${isUsed || cell.isActive ? PLUM : FAINT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`
  if (cell.failed > 0) {
    out += circle(x + r * 0.8, y - r * 0.8, 9.5, `fill="${CORAL}" stroke="${PANEL}" stroke-width="2"`)
    out += text(x + r * 0.8, y - r * 0.8 + 4, cell.failed > 99 ? '99' : cell.failed, { size: 11, fill: PLUM, weight: 700 })
  }
  const extra = cell.running > 1 ? `×${cell.running}` : longest !== undefined ? duration(longest) : cell.count || ''
  const label = cell.note === 'not reported' ? `${NAMES[area]} ?` : `${NAMES[area]}${extra === '' ? '' : ` ${extra}`}`
  const look = cell.isActive ? { fill: SUN, weight: 700 } : isUsed ? { weight: 600 } : { fill: FAINT }
  // The dark edge keeps the name readable where an arrow passes behind it.
  return `${out}<g paint-order="stroke" stroke="${PANEL}" stroke-width="4">${text(x, y + r + (cell.isActive ? 19 : 15), label, look)}</g>`
}

function center(map, now, title) {
  const { x, y } = MIDDLE
  const { since, until } = map.turn
  const isThinking = map.thinkingSince !== null && map.running.size === 0
  const isBusy = map.thinkingSince !== null || map.running.size > 0
  const state = title ?? (isBusy && map.stuck ? 'Stuck?' : isThinking ? 'Thinking' : isBusy ? 'Working' : since === null ? 'Ready' : 'Your turn')
  const ink = isThinking ? PLUM : INK
  let out = circle(x, y, 60, `fill="${PANEL}" stroke="#4a3060" stroke-width="7"`)
  const percent = map.use?.percent
  if (percent != null) {
    const full = 2 * Math.PI * 60
    out +=
      `<circle cx="${x}" cy="${y}" r="60" fill="none" stroke="${percent >= 80 ? CORAL : '#c8a8ff'}" stroke-width="7" stroke-linecap="round"` +
      ` stroke-dasharray="${n((full * percent) / 100)} ${n(full)}" transform="rotate(-90 ${x} ${y})"/>`
  }
  out += circle(x, y, 50, `fill="${isThinking ? SUN : '#3b2150'}"`)
  if (since === null) return out + text(x, y + 6, state, { size: 18, weight: 700 })
  out += text(x, y - 13, state, { size: 13, fill: ink, weight: 600 })
  out += text(x, y + 10, duration((isBusy ? now : (until ?? now)) - since), { size: 19, fill: ink, weight: 700 })
  if (percent != null) out += text(x, y + 28, `context ${percent}%`, { size: 10.5, fill: ink })
  return out
}

/** Round times for the scale: about four, none too close to the end. */
function ticks(length) {
  const sizes = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 21600, 86400].map((s) => s * 1000)
  const size = sizes.find((one) => length / one <= 5) ?? length
  return Array.from({ length: Math.floor((length * 0.94) / size) }, (_, i) => (i + 1) * size)
}

function timeline(map, now) {
  const { lanes, from, to } = lanesOf(map, now)
  const top = MAP_HEIGHT + 34
  // Steps side by side need more room than one row gives.
  const tallness = ({ rows }) => LANE + (rows - 1) * 5
  const height = lanes.reduce((sum, lane) => sum + tallness(lane), 0)
  const length = Math.max(1, to - from)
  const at = (time) => BARS.x + ((time - from) / length) * BARS.width
  const count = map.steps.filter((step) => !step.isPoint).length
  const failed = map.steps.filter((step) => step.isOk === false).length
  const title = map.thinkingSince !== null || map.running.size > 0 ? 'This message' : 'Last message'
  let out = text(20, MAP_HEIGHT + 14, title, { size: 13, weight: 700, anchor: 'start' })
  out += text(BARS.x + BARS.width, MAP_HEIGHT + 14, `${count} ${count === 1 ? 'step' : 'steps'}${failed ? `, ${failed} failed` : ''}`,
    { fill: failed ? CORAL : FAINT, anchor: 'end' })
  for (const tick of ticks(length)) {
    out += `<path d="M${n(at(from + tick))} ${top - 6}v${height + 8}" stroke="#4a3060"/>`
    out += text(at(from + tick), top + height + 15, duration(tick), { size: 10.5, fill: FAINT })
  }
  let y = top
  for (const lane of lanes) {
    const { area, bars, rows } = lane
    const inside = tallness(lane) - 7
    out += text(BARS.x - 10, y + inside / 2 + 5, NAMES[area], { anchor: 'end', size: 12 })
    out += `<path d="M${BARS.x} ${n(y + 1 + inside / 2)}h${BARS.width}" stroke="#38204a"/>`
    const tall = inside / rows
    // Failures come last and fill the lane, so that a short one is not lost among the others.
    for (const bar of [...bars].sort((a, b) => (a.isOk === false) - (b.isOk === false))) {
      const isFailed = bar.isOk === false
      const least = isFailed ? 6 : 3
      const x = Math.min(at(bar.from), BARS.x + BARS.width - least)
      const color = isFailed ? CORAL : bar.to === null ? SUN : area === 'think' ? '#75588a' : SPOTS[area].color
      out +=
        `<rect x="${n(x)}" y="${n(y + 1 + (isFailed ? 0 : bar.row * tall))}" width="${n(Math.max(least, at(bar.to ?? now) - x))}"` +
        ` height="${n(isFailed ? inside : tall - (rows > 1 ? 1 : 0))}" rx="${rows > 2 ? 1.5 : 2.5}" fill="${color}"/>`
    }
    y += tallness(lane)
  }
  return { body: out, height: 34 + height + 26 }
}

/** The whole picture. `isShort` leaves the timeline out, `title` replaces the word in the middle. */
export function picture(map, now, { silent = [], isShort = false, title } = {}) {
  const cells = cellsOf(map, silent)
  const path = moves(map.steps)
  const longest = {}
  for (const { area, since } of map.running.values()) longest[area] = Math.max(longest[area] ?? 0, now - since)
  let body = `<ellipse cx="${MIDDLE.x}" cy="${MIDDLE.y}" rx="${RING.x}" ry="${RING.y}" fill="none" stroke="#38204a" stroke-width="2"/>`
  GROUPS.forEach((one, g) => (body += group(one, g, cells)))
  for (const area of Object.keys(longest)) {
    if (SPOTS[area]) {
      body += `<path d="M${MIDDLE.x} ${MIDDLE.y}L${n(SPOTS[area].x)} ${n(SPOTS[area].y)}" stroke="${SUN}" stroke-width="8" opacity=".28"/>`
    }
  }
  path.forEach((one, i) => (body += move(one, path.length - 1 - i, cells)))
  for (const area of Object.keys(SPOTS)) body += spot(area, cells[area], longest[area])
  body += center(map, now, title)
  let height = MAP_HEIGHT
  if (!isShort && map.turn.since !== null) {
    const under = timeline(map, now)
    body += under.body
    height += under.height
  }
  return {
    height,
    source:
      `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${height}" viewBox="0 0 ${WIDTH} ${height}"` +
      ` font-family="system-ui, sans-serif"><rect width="${WIDTH}" height="${height}" rx="18" fill="${PANEL}"/>${body}</svg>`,
  }
}
