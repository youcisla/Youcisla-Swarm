// Draws the work map: a honeycomb of ten cells and a few lines under it.
// Pure functions. Nothing here moves by itself, so an idle map costs nothing.

export const NAMES = {
  plan: 'Plan', think: 'Think', skills: 'Skills',
  read: 'Read', edit: 'Edit', shell: 'Shell', checks: 'Checks',
  agents: 'Agents', web: 'Web', apps: 'Apps',
}

const ROWS = [
  ['plan', 'think', 'skills'],
  ['read', 'edit', 'shell', 'checks'],
  ['agents', 'web', 'apps'],
]

const SUN = '#ffc21a'
const PLUM = '#2b1237'
const CORAL = '#ff4f38'
// Unused, then used a little, more, most. White text is readable on each.
const FILLS = ['#4a2a5e', '#5b3473', '#6f3f8a', '#8449a2']

const WIDTH = 416
const HEIGHT = 300
const SIDE = 54
const STEP_X = 102
const STEP_Y = 88

export function duration(ms) {
  if (ms < 1000) return '<1s'
  const seconds = Math.floor(ms / 1000)
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

/** What each cell shows. Thinking is active only while no tool is at work. */
export function cellsOf(map) {
  const most = Math.max(1, ...Object.values(map.cells).map((cell) => cell.count))
  return Object.fromEntries(
    Object.entries(map.cells).map(([area, cell]) => {
      const isActive =
        cell.running > 0 || (area === 'think' && map.thinkingSince !== null && map.running.size === 0)
      const level = cell.count === 0 ? 0 : Math.min(3, Math.ceil((cell.count / most) * 3))
      const note =
        cell.failed > 0 ? `${cell.failed} failed` : cell.running > 1 ? `${cell.running} at once` : isActive ? 'now' : ''
      return [area, { ...cell, isActive, level, note, step: map.trail.indexOf(area) }]
    }),
  )
}

function hexagon(x, y) {
  const half = (SIDE * Math.sqrt(3)) / 2
  const points = [[0, -SIDE], [half, -SIDE / 2], [half, SIDE / 2], [0, SIDE], [-half, SIDE / 2], [-half, -SIDE / 2]]
  return points.map(([dx, dy]) => `${(x + dx).toFixed(1)},${(y + dy).toFixed(1)}`).join(' ')
}

export function describe(map) {
  const cells = cellsOf(map)
  const used = Object.entries(cells).filter(([, cell]) => cell.count > 0)
  if (used.length === 0) return 'Work map: nothing yet'
  return 'Work map: ' + used.map(([area, cell]) => `${NAMES[area]} ${cell.count}${cell.note ? ` (${cell.note})` : ''}`).join(', ')
}

/** The honeycomb as one SVG. It holds numbers and fixed names only. */
export function honeycomb(map) {
  const cells = cellsOf(map)
  let body = ''
  ROWS.forEach((row, r) => {
    row.forEach((area, c) => {
      const cell = cells[area]
      const x = WIDTH / 2 + (c - (row.length - 1) / 2) * STEP_X
      const y = HEIGHT / 2 + (r - 1) * STEP_Y
      const ink = cell.isActive ? PLUM : '#ffffff'
      const stroke =
        cell.failed > 0 ? CORAL : cell.isActive || cell.step >= 0 ? SUN : '#8b6a9c'
      const thickness = cell.failed > 0 ? 4 : cell.step >= 0 ? 4 - cell.step : 1
      body +=
        `<polygon points="${hexagon(x, y)}" fill="${cell.isActive ? SUN : FILLS[cell.level]}"` +
        ` stroke="${stroke}" stroke-width="${thickness}" stroke-linejoin="round"/>` +
        `<text x="${x}" y="${y - 14}" fill="${ink}" font-size="15" font-weight="600">${NAMES[area]}</text>`
      if (cell.count > 0) {
        body += `<text x="${x}" y="${y + 12}" fill="${ink}" font-size="22" font-weight="700">${cell.count}</text>`
      }
      if (cell.note) body += `<text x="${x}" y="${y + 29}" fill="${ink}" font-size="12">${cell.note}</text>`
    })
  })
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${HEIGHT}" viewBox="0 0 ${WIDTH} ${HEIGHT}"` +
    ` font-family="system-ui, sans-serif" text-anchor="middle">${body}</svg>`
  )
}

/** The lines under the map, as [text, tone] pairs. */
export function lines(map, now, limit = 4) {
  const out = []
  const running = [...map.running.values()]
  for (const item of running.slice(0, limit)) {
    out.push([`▸ ${NAMES[item.area]}: ${item.label}  ${duration(now - item.since)}`, 'now'])
  }
  if (running.length > limit) out.push([`  and ${running.length - limit} more`, 'dim'])
  if (running.length === 0) {
    out.push(map.thinkingSince === null ? ['Waiting for you', 'dim'] : [`▸ Thinking  ${duration(now - map.thinkingSince)}`, 'now'])
  }
  if (map.edits > 0) {
    out.push([`${map.edits} ${map.edits === 1 ? 'edit' : 'edits'} since the last passing check`, 'warn'])
  }
  return out
}

/** Things about skills worth knowing, each one a full sentence. */
export function notices(map) {
  return [
    ...[...map.unseen].map(([name, why]) => [`${name}: skill text not seen loading (${why})`, 'note']),
    ...[...map.shared].map(([name, places]) => [`More than one skill is named ${name}: ${places.join(', ')}`, 'note']),
  ].slice(-3)
}

export function history(map) {
  return map.recent.map((item) => [
    `${item.isOk ? '✓' : '✗'} ${NAMES[item.area]}: ${item.label}  ${duration(item.ms)}`,
    item.isOk ? 'dim' : 'bad',
  ])
}

const TONES = {
  now: { weight: 'semibold' },
  warn: { color: 'warning' },
  note: { color: 'warning', wrap: 'wrap' },
  bad: { color: 'error' },
  dim: { dimColor: true },
}

/** The whole pane, for the app and the room in `e`. `top` goes above the map. */
export function pane(elements, e, map, now, top = []) {
  const { Box, Text, Svg } = elements
  const { bodyColumns = 40, placement, scroll } = e.props
  const line = ([text, tone]) => Text({ wrap: 'truncate', ...TONES[tone], children: [text] })
  const column = (children) => Box({ flexDirection: 'column', children: [...top, ...children] })
  const now_ = lines(map, now).map(line)
  if (placement === 'widget') return column(now_)

  const isTerminal = e.surface === 'terminal'
  const rows = scroll?.bodyRows ?? 0
  const below = [...now_]
  if (map.skills.length > 0) below.push(line([`Skills: ${map.skills.slice(-6).join(', ')}`, 'dim']))
  below.push(...notices(map).map(line))
  // A short pane keeps what is happening and leaves the past out.
  if (!isTerminal || rows >= 24) below.push(...history(map).map(line))

  if (!isTerminal && Svg) {
    return column([Svg({ source: honeycomb(map), alt: describe(map), width: placement === 'inline' ? 300 : WIDTH }), ...below])
  }
  if (bodyColumns >= 44 && rows >= 17) return column([tiles(elements, map), ...below])
  return column([line([describe(map).replace('Work map: ', ''), 'dim']), ...below])
}

/** The same honeycomb for a terminal, in bordered tiles: 44 columns, 12 rows. */
function tiles({ Box, Text }, map) {
  const cells = cellsOf(map)
  const tile = (area) => {
    const cell = cells[area]
    const value = cell.failed > 0 ? `✗ ${cell.failed}` : cell.running > 1 ? `×${cell.running}` : cell.count || '·'
    const look = cell.isActive ? { backgroundColor: SUN, color: PLUM } : cell.count === 0 ? { dimColor: true } : {}
    const border =
      cell.failed > 0 ? { borderColor: 'error' } : cell.step >= 0 ? { borderColor: 'warning' } : { borderDimColor: true }
    return Box({
      flexDirection: 'column',
      alignItems: 'center',
      width: 11,
      borderStyle: cell.step === 0 ? 'bold' : 'round',
      ...border,
      children: [
        Text({ ...look, bold: cell.isActive, children: [` ${NAMES[area]} `] }),
        Text({ ...(cell.failed > 0 ? { color: 'error' } : {}), children: [String(value)] }),
      ],
    })
  }
  return Box({
    flexDirection: 'column',
    alignItems: 'center',
    width: 44,
    children: ROWS.map((row) => Box({ flexDirection: 'row', children: row.map(tile) })),
  })
}
