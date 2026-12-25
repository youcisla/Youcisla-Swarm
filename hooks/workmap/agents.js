// Who is working on what: Claude and its agents side by side on one time line,
// and what each agent handed back. Built from a recording. What an agent was
// asked and answered is free text, so it is passed in and never recorded.

import { NAMES, duration } from './draw.js'
import { CORAL, FAINT, INK, PANEL, SOFT, SUN, WIDTH, colorOf, text } from './picture.js'
import { busy, heading, kit, lane, written } from './style.js'

const MAX_LANES = 10
const LANE = 34
const TOP = 58
const LEFT = 84

/**
 * The agents of the last message that used any, and Claude's own steps in that
 * time. `asked` and `answered` hold text by step id.
 */
export function crew(recording, now, { asked = new Map(), answered = new Map() } = {}) {
  let turn = 0
  const agents = new Map()
  const steps = new Map()
  for (const [at, kind, ...v] of recording.events) {
    if (kind === 'turn') turn += 1
    else if (kind === 'begin') {
      const step = { area: v[1], label: v[2], isMain: v[3], owner: v[5], from: at, to: null, isOk: null, turn }
      steps.set(v[0], step)
      if (v[1] === 'agents') agents.set(v[0], { ...step, id: v[0], steps: [], label: asked.get(v[0]) ?? v[2], answer: answered.get(v[0]) ?? '' })
    } else if (kind === 'name' && steps.has(v[0])) {
      steps.get(v[0]).label = v[1]
      if (agents.has(v[0]) && !asked.has(v[0])) agents.get(v[0]).label = v[1]
    } else if (kind === 'end' && steps.has(v[0])) {
      const end = { to: at, isOk: v[1] }
      Object.assign(steps.get(v[0]), end)
      if (agents.has(v[0])) Object.assign(agents.get(v[0]), end)
    }
  }
  const last = Math.max(0, ...[...agents.values()].map((agent) => agent.turn))
  const all = [...agents.values()].filter((agent) => agent.turn === last || agent.to === null)
  const shown = all.slice(-MAX_LANES).map((agent, i) => ({ ...agent, number: all.length - Math.min(all.length, MAX_LANES) + i + 1 }))
  const byId = new Map(shown.map((agent) => [agent.id, agent]))
  for (const step of steps.values()) byId.get(step.owner)?.steps.push(step)
  const from = Math.min(...shown.map((agent) => agent.from))
  const to = Math.max(...shown.map((agent) => agent.to ?? now))
  const own = [...steps.values()].filter((step) => step.isMain && step.area !== 'agents' && step.from <= to && (step.to ?? now) >= from)
  return { agents: shown, hidden: all.length - shown.length, own, from, to }
}

/** "Read 3, Shell 1", most used first. */
function work(steps) {
  const counts = {}
  for (const { area } of steps) counts[area] = (counts[area] ?? 0) + 1
  return Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([area, count]) => `${NAMES[area]} ${count}`).join(', ')
}

/** The lines about each agent, as [text, tone, id, more], like the ones in draw.js. */
export function agentLines({ agents, hidden }, now) {
  if (agents.length === 0) return [['No agents yet. They appear here when Claude hands out work.', 'dim']]
  const out = []
  if (hidden > 0) out.push([`${hidden} earlier ${hidden === 1 ? 'agent is' : 'agents are'} not shown`, 'dim'])
  for (const agent of agents) {
    const isRunning = agent.to === null
    const mark = isRunning ? '▸' : agent.isOk ? '✓' : agent.isOk === null ? '•' : '✗'
    const [label, ms] = [`${agent.number}. ${agent.label}`, (agent.to ?? now) - agent.from]
    out.push([`${mark} ${label}  ${duration(ms)}`, isRunning ? 'now' : agent.isOk === false ? 'bad' : '', undefined, { mark, area: 'agents', label, ms }])
    const current = agent.steps.findLast((step) => step.to === null)
    const failed = agent.steps.filter((step) => step.isOk === false).length
    if (agent.steps.length > 0) out.push([`   ${work(agent.steps)}${failed > 0 ? `, ${failed} failed` : ''}`, 'dim'])
    if (current) out.push([`   Now: ${NAMES[current.area]}: ${current.label}`, 'dim'])
    if (agent.answer) out.push([`   Handed back: ${agent.answer}`, 'open'])
  }
  return out
}

const n = (value) => String(Math.round(value * 10) / 10)

/** The time line as one SVG. It holds numbers and fixed words only, like the map. */
export function agentPicture({ agents, own, from, to }, now, full = WIDTH) {
  const length = Math.max(1, to - from)
  const width = full - LEFT - 24
  const at = (time) => LEFT + ((Math.min(to, Math.max(from, time)) - from) / length) * width
  const laneY = (i) => TOP + i * LANE
  const height = laneY(agents.length) + LANE + 14
  const bar = (step, y, tall) => {
    const x = at(step.from)
    const color = step.isOk === false ? CORAL : step.to === null ? SUN : colorOf(step.area)
    return `<rect x="${n(Math.min(x, LEFT + width - 3))}" y="${n(y)}" width="${n(Math.max(3, at(step.to ?? now) - x))}" height="${tall}" rx="2.5" fill="${color}"/>`
  }
  const running = agents.filter((agent) => agent.to === null).length
  let body = text(20, 28, running > 0 ? `${running} of ${agents.length} working` : `${agents.length} ${agents.length === 1 ? 'agent' : 'agents'}, all done`, { size: 15, weight: 700, anchor: 'start' })
  body += text(LEFT + width, 28, duration(length), { size: 12, fill: FAINT, anchor: 'end' })
  body += text(LEFT - 12, TOP + 5, 'Claude', { size: 13, weight: 700, anchor: 'end' })
  body += `<path d="M${LEFT} ${TOP}h${width}" stroke="#4a3060" stroke-width="2"/>`
  const lanes = agents.map((agent, i) => ({
    agent,
    y: laneY(i + 1),
    start: at(agent.from),
    end: at(agent.to ?? now),
    color: agent.isOk === false ? CORAL : agent.to === null ? SUN : colorOf('agents'),
  }))
  // Down when the work is handed out, up when the answer comes back. Drawn first, so that they pass behind the lanes.
  for (const { agent, y, start, end, color } of lanes) {
    body += `<path d="M${n(start)} ${TOP}V${y}" stroke="${color}" stroke-width="1.5" stroke-dasharray="2 3" opacity=".7"/>`
    if (agent.to === null) continue
    body += `<path d="M${n(end)} ${y}V${TOP + 9}" stroke="${color}" stroke-width="1.5" opacity=".7"/>`
    body += `<path d="M${n(end)} ${TOP + 3}l-4 8h8z" fill="${color}"/>`
  }
  for (const { agent, y, start, end, color } of lanes) {
    body += `<rect x="${n(Math.min(start, LEFT + width - 4))}" y="${y - 10}" width="${n(Math.max(4, end - start))}" height="20" rx="6" fill="${PANEL}" stroke="${color}" stroke-width="1.5"/>`
    for (const step of agent.steps) body += bar(step, y - 6, 12)
    body += text(LEFT - 12, y + 5, `Agent ${agent.number}`, { size: 12, fill: agent.to === null ? SUN : INK, anchor: 'end' })
  }
  for (const step of own) body += bar(step, TOP - 6, 12)
  return {
    height,
    source:
      `<svg xmlns="http://www.w3.org/2000/svg" width="${full}" height="${height}" viewBox="0 0 ${full} ${height}"` +
      ` font-family="system-ui, sans-serif"><rect width="${full}" height="${height}" rx="18" fill="${PANEL}"/>${body}</svg>`,
  }
}

/** The same time line for a terminal, as rows of pieces. */
export function agentBars({ agents, own, from, to }, now, columns = 45) {
  if (agents.length === 0) return []
  const scale = { from, to, room: Math.max(10, columns - 16) }
  const row = (name, color, start, end, steps) =>
    lane(name, color, [[start, end, { text: '━', color: FAINT }], ...steps.map((step) => busy(step, now))], scale, duration(end - start).padStart(columns - 8 - scale.room))
  const running = agents.filter((agent) => agent.to === null).length
  return [
    heading(running > 0 ? `${running} of ${agents.length} working` : `${agents.length} ${agents.length === 1 ? 'agent' : 'agents'}, all done`, duration(to - from), columns),
    lane('Claude', INK, own.map((step) => busy(step, now)), scale, ' '.repeat(columns - 8 - scale.room)),
    ...agents.map((agent) => row(`Agent ${agent.number}`, agent.to === null ? SUN : agent.isOk === false ? CORAL : SOFT, agent.from, agent.to ?? now, agent.steps)),
  ]
}

/** The pane for the app and the room in `e`. `top` goes above it. */
export function agentPane(elements, e, found, now, top = []) {
  const { bodyColumns = 64 } = e.props
  const { Box, Svg } = elements
  const isTerminal = e.surface === 'terminal'
  const { card, list, framedPicture } = kit(elements, isTerminal)
  const below = list(agentLines(found, now), bodyColumns - 2)
  const column = (children) => Box({ flexDirection: 'column', children: [...top, ...children] })
  if (found.agents.length === 0) return column([card(below)])
  if (!isTerminal && Svg) {
    const width = Math.round(Math.min(1100, Math.max(300, bodyColumns * 7.5)))
    const { source, height } = agentPicture(found, now, width)
    return column([framedPicture({ source, alt: `${found.agents.length} agents side by side`, width, height }), card([Box({ flexDirection: 'column', children: below })])])
  }
  return column([card([...agentBars(found, now, bodyColumns - 2).map((row) => written(elements, row)), ...below])])
}
