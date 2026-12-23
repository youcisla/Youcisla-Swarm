// What a session changed, what was checked, what was not, and what it cost.
// Built from a recording, so it holds the same masked names and no free text.

import { NAMES, duration } from './draw.js'
import { replay } from './recording.js'

const MAX_NAMES = 8

const some = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`

function list(names) {
  const more = names.length - MAX_NAMES
  return names.slice(0, MAX_NAMES).join(', ') + (more > 0 ? ` and ${more} more` : '')
}

const add = (counts, key) => counts.set(key, (counts.get(key) ?? 0) + 1)
const counted = (counts) => [...counts].map(([name, count]) => (count > 1 ? `${name} ×${count}` : name))

/** The facts, in the order they happened. */
export function gather(recording) {
  const calls = new Map() // id -> { area, label }
  const facts = {
    edited: new Map(), // file -> how many edits
    unchecked: new Map(), // the same, since the last check that passed
    checks: new Map(), // check -> { runs, last }
    failed: new Map(), // "Shell: curl" -> how often
    agents: 0,
    open: 0,
    usd: null,
  }
  for (const [, kind, ...v] of recording.events) {
    if (kind === 'begin') {
      calls.set(v[0], { area: v[1], label: v[2] })
      if (v[1] === 'agents') facts.agents += 1
    } else if (kind === 'name' && calls.has(v[0])) calls.get(v[0]).label = v[1]
    else if (kind === 'use' && v[1] != null) facts.usd = v[1]
    else if (kind === 'end' && calls.has(v[0])) {
      const { area, label } = calls.get(v[0])
      const isOk = v[1]
      calls.delete(v[0])
      if (area === 'checks') {
        facts.checks.set(label, { runs: (facts.checks.get(label)?.runs ?? 0) + 1, last: isOk })
        if (isOk) facts.unchecked.clear()
      } else if (isOk === false) add(facts.failed, `${NAMES[area]}: ${label}`)
      else if (area === 'edit') {
        add(facts.edited, label)
        add(facts.unchecked, label)
      }
    }
  }
  facts.open = calls.size
  return facts
}

const total = (counts) => [...counts.values()].reduce((sum, count) => sum + count, 0)

/** `now` is the time since the recording started, for a session that is still going. */
export function recap(recording, now = recording.events.at(-1)?.[0] ?? 0) {
  const { map } = replay(recording)
  const facts = gather(recording)
  const worked = map.worked + (map.thinkingSince === null ? 0 : now - map.thinkingSince)
  const title = [
    some(map.cells.think.count, 'message'), `${duration(worked)} of work`,
    ...(facts.usd ? [facts.usd < 0.01 ? 'under $0.01' : `about $${facts.usd.toFixed(2)}`] : []),
  ].join(', ')

  const checks = [...facts.checks].map(([name, { runs, last }]) => {
    const result = last === null ? 'result not reported' : last ? 'passed' : 'failed'
    return `${last === null ? '•' : last ? '✓' : '✗'} ${name} ${result}${runs > 1 ? ` on the last of ${runs} runs` : ''}`
  })

  const unproven = []
  if (facts.unchecked.size > 0) {
    unproven.push(`${some(total(facts.unchecked), 'edit')} with no passing check afterwards: ${list([...facts.unchecked.keys()])}`)
  }
  const failing = [...facts.checks].filter(([, { last }]) => last === false).map(([name]) => name)
  if (failing.length > 0) unproven.push(`Still failing when last run: ${list(failing)}`)
  if (facts.open > 0) unproven.push(`${some(facts.open, 'step')} without a result so far`)

  const used = [
    ...(map.skills.length > 0 ? [`Skills: ${list(map.skills)}`] : []),
    ...(facts.agents > 0 ? [some(facts.agents, 'agent')] : []),
    ...['web', 'apps'].filter((area) => map.cells[area].count > 0).map((area) => `${NAMES[area]}: ${some(map.cells[area].count, 'call')}`),
  ]

  return {
    title,
    sections: [
      ['Changed', facts.edited.size > 0 ? [`${some(facts.edited.size, 'file')}: ${list(counted(facts.edited))}`] : ['No file edits seen']],
      ['Checked', checks.length > 0 ? checks : ['No test, linter or type checker was seen']],
      ['Not proven', unproven.length > 0 ? unproven : facts.edited.size > 0 ? ['Nothing left over'] : []],
      ['Failed steps', facts.failed.size > 0 ? [list(counted(facts.failed))] : []],
      ['Used', used],
    ].filter(([, rows]) => rows.length > 0),
    note:
      'Files changed by shell commands are not seen, and a passing check does not prove that it covers the edits.' +
      (recording.isCut ? ' The session was longer than what is kept, so its end is missing here.' : ''),
  }
}

export function recapText(recording, now) {
  const { title, sections, note } = recap(recording, now)
  return [`Session recap: ${title}`, ...sections.flatMap(([name, rows]) => ['', name, ...rows.map((row) => `  ${row}`)]), '', note].join('\n')
}

// A file can be named anything, also like a link or a tag.
const plain = (value) => value.replace(/[\\`*_[\]<>#|@~]/g, (c) => `\\${c}`)

/** The same as Markdown, to paste into a pull request. */
export function recapMarkdown(recording, now) {
  const { title, sections, note } = recap(recording, now)
  return [
    '## Session recap', '', plain(title), '',
    ...sections.flatMap(([name, rows]) => [`### ${name}`, '', ...rows.map((row) => `- ${plain(row)}`), '']),
    `_${note}_`, '',
  ].join('\n')
}
