// A made-up session, to see every part of the map before you have one of your
// own. What the map shows for it comes from the same code as for a real one.

import { append, createRecording } from './recording.js'
import { classify, createMap } from './state.js'

const bash = (command) => ({ tool: 'Bash', command })
const read = (file_path) => ({ tool: 'Read', file_path })
const edit = (file_path) => ({ tool: 'Edit', file_path })

// Seconds from the start, seconds it takes, the call, and what else is known.
// `by` names the agent that made the call, `as` the agent that a call starts.
const STEPS = [
  { at: 0, turn: true },
  { at: 1.2, takes: 0.9, call: { tool: 'Skill', skill: 'verify-first' }, isSkill: true },
  { at: 2.7, takes: 0.9, call: read('app/cart.py') },
  { at: 3.8, takes: 0.9, call: read('tests/test_cart.py') },
  { at: 6.2, takes: 1.3, call: edit('tests/test_cart.py') },
  { at: 8.1, takes: 2.2, call: bash('pytest -q'), isBad: true },
  { at: 11.6, takes: 1.4, call: edit('app/cart.py') },
  { at: 13.6, takes: 2.4, call: bash('pytest -q') },
  { at: 16.4, takes: 1.3, call: bash('ruff check .') },
  { at: 18.6, done: true, use: [31_000, 0.12, 16] },
  { at: 24, turn: true },
  { at: 25.1, takes: 0.7, call: { tool: 'TodoWrite' } },
  { at: 26.4, takes: 9.4, as: 'security', label: 'Review the security', answer: 'No secret or injection found. The price comes from the server.' },
  { at: 26.7, takes: 10.9, as: 'speed', label: 'Measure the speed', answer: 'Totals take 3 ms for 500 items, as before.' },
  { at: 27, takes: 7.2, as: 'edges', label: 'Look for edge cases', answer: 'An empty cart with a discount shows a negative total.' },
  { at: 27.6, takes: 1.8, call: read('app/cart.py'), by: 'security' },
  { at: 28, takes: 3.1, call: bash('python bench.py'), by: 'speed' },
  { at: 28.1, takes: 1.5, call: read('app/discounts.py'), by: 'edges' },
  { at: 30, takes: 2.6, call: { tool: 'WebFetch', url: 'https://docs.example.com/cart' }, by: 'security' },
  { at: 30.2, takes: 2.4, call: bash('pytest -q -k empty'), by: 'edges', isBad: true },
  { at: 31.9, takes: 3.4, call: { tool: 'mcp__metrics__query' }, by: 'speed' },
  { at: 33.2, takes: 1.6, call: read('app/api.py'), by: 'security' },
  { at: 39, takes: 1.4, call: edit('app/cart.py') },
  { at: 41, takes: 2.3, call: bash('pytest -q') },
  { at: 44.2, takes: 1.1, call: bash('youcisla-swarm gate "git push --force"') },
  { at: 46, takes: 1.2, call: edit('README.md') },
  { at: 48.6, done: true, use: [58_000, 0.31, 29] },
]

/** The session as a recording, with what each agent was asked and answered. */
export function sample(startedAt = 0) {
  const recording = createRecording(0)
  const map = createMap((now, ...event) => append(recording, now, ...event))
  const [asked, answered, ids] = [new Map(), new Map(), new Map()]
  const moments = STEPS.flatMap((step) => {
    const from = step.at * 1000
    if (step.turn) return [[from, () => map.turnStarted(from)]]
    if (step.done) {
      return [[from, () => {
        map.measured(step.use[0], step.use[1], from, step.use[2])
        map.turnEnded(from)
      }]]
    }
    const to = Math.round((step.at + step.takes) * 1000)
    let id
    const begin = () => {
      id = step.as
        ? map.begin({ area: 'agents', label: step.label }, from)
        : map.begin(classify(step.call), from, step.by === undefined, ids.get(step.by))
      if (!step.as) return
      ids.set(step.as, id)
      asked.set(id, step.label)
      answered.set(id, step.answer)
    }
    const end = () => {
      if (step.isSkill) map.skillLoaded(step.call.skill, to)
      map.end(id, !step.isBad, to)
    }
    return [[from, begin], [to, end]]
  })
  moments.sort((a, b) => a[0] - b[0]).forEach(([, run]) => run())
  recording.startedAt = startedAt
  return { recording, asked, answered }
}
