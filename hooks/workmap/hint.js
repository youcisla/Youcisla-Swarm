// Which skills may fit what the person just typed. Words are matched on this computer,
// with the same weights as the router (youcisla_swarm/lexical.py). Matching words is good
// enough for a short list, but not to choose: on real requests it is often wrong. So
// Claude gets up to three names with what they do, and decides.

import { typed } from './lessons.js'
import { ENDS, SKILLS, SKIP, WORDS } from './skill-words.js'

const ENOUGH = 2 // how much the words must add up to
const CLEAR = 0.4 // a word that says something about the skill, and two are needed
const SHARE = 0.5 // of the best skill's score
const KNOWN = 0.4 // of the words must be known at all
const MOST = 3
const PLUGIN = 'youcisla-swarm'

const skipped = new Set(SKIP)

function stem(word) {
  const end = ENDS.find((one) => word.length - one.length >= 3 && word.endsWith(one))
  if (end) word = word.slice(0, -end.length) + (end === 'ied' || end === 'ies' ? 'y' : '')
  const last = word.at(-1)
  return word.length > 3 && last === word.at(-2) && !'aeiouls'.includes(last) ? word.slice(0, -1) : word
}

/** The skills that may fit, best first, as [name, summary]. Links, paths, code and pastes do not count. */
export function shortlist(text) {
  const plain = typed(text).replace(/`[^`]*`/g, ' ').replace(/https?:\/\/\S+|\S*[\\/]\S*|\S+\.\w{2,4}\b/g, ' ')
  const all = plain.toLowerCase().replace(/['\u2019]/g, '').match(/[a-z0-9]+/g) ?? []
  const words = new Set(all.filter((word) => word.length > 1 && !skipped.has(word)).map(stem))
  // Two words say too little, and a long text says a bit of everything.
  if (words.size < 3 || words.size > 60) return []
  const scores = new Map()
  let known = 0
  for (const word of words) {
    const row = Object.hasOwn(WORDS, word) ? WORDS[word] : []
    if (row.length > 0) known += 1
    for (let i = 0; i < row.length; i += 2) {
      const one = scores.get(row[i]) ?? { score: 0, clear: 0 }
      one.score += row[i + 1]
      if (row[i + 1] >= CLEAR) one.clear += 1
      scores.set(row[i], one)
    }
  }
  if (known / words.size < KNOWN) return []
  const found = [...scores]
    .filter(([, { score, clear }]) => score >= ENOUGH && clear >= 2)
    .sort((a, b) => b[1].score - a[1].score || a[0] - b[0])
  return found.filter(([, { score }]) => score >= SHARE * found[0][1].score).slice(0, MOST).map(([n]) => SKILLS[n])
}

/** What Claude reads beside the prompt. */
export const hintFor = (skills) =>
  [
    '<youcisla-swarm-hint>',
    'These skills may fit the request. They were found by matching words, so some or all may be wrong.',
    ...skills.map(([name, about]) => `- ${PLUGIN}:${name}: ${about}`),
    'If one really fits, load it with the Skill tool before you start. If none does, go on and do not mention this.',
    '</youcisla-swarm-hint>',
  ].join('\n')
