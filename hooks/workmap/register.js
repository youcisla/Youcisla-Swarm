// The work map: a pane beside the chat that shows what Claude is doing.
// It reads tool calls from the conversation once Claude Code has written them
// down. Never add a hook on a tool call, an agent's start or a permission: such a
// hook could approve or change a call, and everyone who installs the plugin is
// warned about it. The map makes no network request, reads no file and calls no
// model. It writes a file only for `/work-map export`, `share`, `gif` and `recap save`,
// and a lesson only when the person clicks where to keep it. See docs/work-map.md.

import { clean, createMap, skillName } from './state.js'
import { LESSONS, pane } from './draw.js'
import { createFinish } from './finish.js'
import { hintFor, shortlist } from './hint.js'
import { SHOWN, answersIn, createLessons, isPlain, markOf, questionFor, withLesson } from './lessons.js'
import { page } from './page.js'
import { INK, SOFT } from './picture.js'
import { kit } from './style.js'
import { agentLines, agentPane, crew } from './agents.js'
import { recapMarkdown, recapText } from './recap.js'
import { gifName, gifPage } from './replay-gif.js'
import { sample } from './sample.js'
import { shareName, sharePage } from './share.js'
import { createReader } from './transcript.js'
import {
  MAX_RECORDINGS, append, compare, createRecording, fileName, mask, redactNames, replay, summary,
} from './recording.js'

const PANE = 'work-map'
const TITLE = 'Work map'
const PREFIX = 'recording:'
// At most four drawings a second while things change, one a second while
// something runs, and none at all when idle or closed.
const SETTLE_MS = 250
const TICK_MS = 1000
// While Claude works and someone looks or records, the newest rows are read
// twice a second. Otherwise the whole turn is read once, when it ends.
const READ_MS = 500
const NEWEST = 50
// A replay plays in about 20 seconds, however long the recording is. With fewer
// than ten events it is shorter, because nobody waits longer than this for one.
const PLAY_MS = 20_000
const PLAY_STEPS = 80
const PLAY_LONGEST_MS = 2000
const WHOLE_TURN = 2000
// What this conversation keeps in memory for the recap, the agents and the GIF.
const MAX_IN_MEMORY = 10_000
const USAGE = [
  '/work-map                 show or hide the map',
  '/work-map hints on|off    name skills to Claude that may fit what you type',
  '/work-map finish on|off   hold Claude when it stops without proof that its edits work',
  '/work-map lessons         what this session taught, to keep for the next one (on|off)',
  '/work-map auto on|off     open the map by itself when a session starts',
  '/work-map record on|off   record what the map shows, on this computer',
  '/work-map list            list the recordings, newest first',
  '/work-map replay 1        step through a recording',
  '/work-map compare 2 1     find where two recordings first differ',
  '/work-map export 1        save a recording as a web page in this folder',
  '/work-map share           save a picture of this session to post, without any names',
  '/work-map recap           what changed, what was checked, what was not, and the cost',
  '/work-map recap save      the same as a Markdown file in this folder',
  '/work-map agents          who is working on what, and what each agent handed back',
  '/work-map gif             save this session as a GIF that plays forever, without any names',
  '/work-map demo            play a made-up session. recap demo and gif demo work too',
  '/work-map sources         what this app reports to the map, and what it does not',
  '/work-map delete 1|all    delete recordings',
].join('\n')

// What Claude Code may or may not tell the map, and what each one feeds.
const SOURCES = {
  notes: 'Hooks and memory notes',
  skills: 'Skill text being loaded',
  asks: 'Permission prompts',
  usage: 'Context and cost of each turn',
}

// The first release checked with a list that scrolls alone. An older one may refuse the whole pane.
const SCROLLS_PART = [2, 1, 357]

const heard = new Set() // the SOURCES that reported something
let hasFinishedTurn = false
const agents = new Map() // agent id -> { label, kept, item }
const asked = new Map() // an agent's step on the map -> its task, never recorded
const answered = new Map() // the same -> how its answer starts, never recorded
let session = remembered() // this conversation, in memory only
let isAgentView = false
let recording = null // what is being recorded: { key, data, saved, isCutSaved }
let listed = [] // the keys behind the numbers `/work-map list` last showed
let playing = null // the recording in the pane: { data, title, at, isRunning }
let opened = null // the result whose details are shown: { id, rows }
let picked = null // the kind of work whose steps are listed
let listPage = 0 // which part of that list is shown
let suggested = [] // lessons to offer: { mark, text, why }
let editing = null // the mark of the lesson being edited
let lessonNote = '' // what became of the last one
let isLessonSaid = false // whether the person was told that there are some
const settled = new Set() // marks of lessons that were kept or refused in this session
const reworded = new Map() // mark of a lesson -> the person's own words for it
const hinted = new Set() // skills already named to Claude in this conversation
let lastHint = '' // their names for the newest prompt, shown in the pane
let isHintsOff = false
let finishing = 'af' // when the finish check runs: 'on' always, 'off' never, 'af' for a task given to /af
let isAf = false // whether the newest message is such a task
let canScrollPart = false // whether this Claude Code can scroll the list alone
let lastDrawn = null // shown again if a drawing ever fails
let warned = null // the loop the person was told about
let isOpen = false
let hasOpened = false // once closed, the map stays closed for this session
let isDrawQueued = false
let isTicking = false
let isWatching = false
let isFollowed = false // whether the last read was moments ago, so times are known
let reading = Promise.resolve() // one read at a time

function remembered() {
  return { ...createRecording(Date.now()), limit: MAX_IN_MEMORY }
}

const lessons = createLessons()
const map = createMap((now, ...event) => {
  append(session, now, ...event)
  if (recording) append(recording.data, now, ...event)
})
const proof = createFinish()
const reader = createReader(map, lessons, proof)

function draw($) {
  tick($)
  watch($)
  if (!isOpen || isDrawQueued) return
  isDrawQueued = true
  $.clock.after(SETTLE_MS, () => {
    isDrawQueued = false
    if (isOpen) $.ui.invalidate('ui.render')
  })
}

/** Tells the person once that Claude repeats itself, if the map is open. */
function warn($) {
  const { stuck } = map.get()
  if (!stuck || !isOpen || warned === stuck.label) return
  warned = stuck.label
  $.ui.toast(`Claude may be stuck: the same step ${stuck.isFailed ? 'failed' : 'came back'} ${stuck.count} times`)
}

/** Shows what a result came from, or hides it again. */
async function toggle($, id) {
  const detail = reader.detail(id)
  if (opened?.id === id || !detail) opened = null
  else {
    const rows = [`Ran: ${detail.ran}`, ...(detail.why ? [`Answer: ${detail.why}`] : [])]
    // Someone may share their screen.
    const safe = await $.session.redact(rows.join('\n')).catch(() => 'The details could not be checked for secrets, so they stay hidden.')
    opened = { id, rows: safe.split('\n') }
  }
  $.ui.invalidate('ui.render')
}

/** Moves a replay forward until its end, a pause, or the pane closing. */
function play($) {
  const current = playing
  const last = current.data.events.length
  const step = Math.max(1, Math.ceil(last / PLAY_STEPS))
  $.clock.after(Math.min(PLAY_LONGEST_MS, Math.round((PLAY_MS * step) / Math.max(1, last))), () => {
    if (!isOpen || playing !== current || !current?.isRunning) return
    current.at = Math.min(last, current.at + step)
    current.isRunning = current.at < last
    $.ui.invalidate('ui.render')
    if (current.isRunning) play($)
  })
}

// ----- Lessons: nothing is stored before a click -----

const REFUSED = 'lessons-refused' // marks only, never the words
const MAX_REFUSED = 500
// Who can have typed a prompt. Notices, other sessions, channels and plugins cannot.
const TYPED = new Set(['composer', 'bridge', 'sdk'])

// ----- Hints: which skills may fit what was typed -----

/** The skills to name to Claude for this prompt. Each is named once in a conversation. */
function hintsFor(e) {
  // A message typed while Claude works is about the task at hand.
  if (isHintsOff || !TYPED.has(e.origin?.kind) || e.command || e.isMeta || e.turnId !== undefined) return []
  const loaded = map.get().skills
  return shortlist(e.text).filter(([name]) => !hinted.has(name) && !loaded.includes(name))
}

async function hints($, value) {
  if (value === 'on' || value === 'off') {
    await $.store.set('isHintsOff', value === 'off')
    isHintsOff = value === 'off'
    if (isHintsOff) lastHint = ''
    draw($)
    return isHintsOff ? 'Claude gets no more hints about skills. To turn them on again: /work-map hints on' : 'Claude gets hints again.'
  }
  return `Hints are ${isHintsOff ? 'off' : 'on'}. When words in your request match a skill, Claude gets up to three names and decides itself. Change it with /work-map hints on|off`
}

// ----- The finish check: it speaks up once Claude wants to stop, and never before -----

async function finish($, value) {
  if (['on', 'off', 'af'].includes(value)) {
    await $.store.set('finish', value)
    finishing = value
  }
  return {
    on: 'The finish check is on for every message. When Claude stops and its edits are not proven, it is sent back, at most three times. This uses more tokens. To change it: /work-map finish af|off',
    off: 'The finish check is off, for /af too. To bring it back: /work-map finish on|af',
    af: 'The finish check runs for tasks you give with /af. For every message: /work-map finish on. Never: /work-map finish off',
  }[finishing]
}

/** What to send Claude back with, or null when it may stop. */
async function held($, e) {
  if (finishing === 'off' || (finishing === 'af' && !isAf)) return null
  // Something still runs and will wake Claude, for example the tests.
  if (e.background_tasks?.length > 0) return null
  await follow($, WHOLE_TURN)
  return proof.hold()
}

const refused = async ($) => {
  const marks = await $.store.get(REFUSED)
  return Array.isArray(marks) ? marks : []
}

/** Where a lesson can be kept: this project's instructions, or the person's own for every project. */
async function lessonFile($, isForAll) {
  if (!isForAll) return 'CLAUDE.md'
  const folder = await $.env.get('CLAUDE_CONFIG_DIR')
  if (folder) return `${folder}/CLAUDE.md`
  const home = (await $.env.get('HOME')) ?? (await $.env.get('USERPROFILE'))
  if (!home) throw new Error('your home folder is not known')
  return `${home}/.claude/CLAUDE.md`
}

const readOr = async ($, path, other) => ((await $.fs.exists(path)) ? $.fs.read(path) : other)

// The small and cheap one. It reads a few messages and writes a few lines.
const ASKED_MODEL = 'haiku'
const ENOUGH = 3 // typed sentences before asking makes sense
let learned = [] // lessons from the model's answer: { text, why }
let isAsking = false
let isLessonsOff = false
let conversation = 0 // counts new starts, so that a slow answer never reaches the next conversation

function forgetLessons() {
  conversation += 1
  lessons.reset()
  suggested = []
  learned = []
  isAsking = false
  settled.clear()
  reworded.clear()
  editing = null
  lessonNote = ''
  isLessonSaid = false
}

/** Looks at what the session taught, when Claude has finished. */
async function suggest($) {
  const current = conversation
  isLessonsOff = (await $.store.get('isLessonsOff')) === true
  if (isLessonsOff) {
    suggested = []
    return
  }
  const found = [...lessons.get()]
  for (const one of learned) if (!found.some(({ text }) => markOf(text) === markOf(one.text))) found.push(one)
  if (found.length === 0) return
  const no = new Set([...(await refused($)), ...settled])
  const known = []
  for (const isForAll of [false, true]) {
    const text = await lessonFile($, isForAll).then((path) => readOr($, path, '')).catch(() => '')
    known.push(text)
  }
  const next = []
  for (const { text, why } of found) {
    const mark = markOf(text)
    if (no.has(mark) || known.some((content) => withLesson(content, text) === null)) continue
    // A lesson that holds a secret is dropped, not masked.
    if ((await $.session.redact(text).catch(() => '')) !== text) continue
    next.push({ mark, text: reworded.get(mark) ?? text, why })
  }
  if (current === conversation) suggested = next
}

function tellLessons($) {
  if (suggested.length === 0 || isLessonSaid) return
  isLessonSaid = true
  const some = suggested.length === 1 ? 'One lesson' : `${suggested.length} lessons`
  $.ui.toast(`${some} from this session to keep? See /work-map lessons`)
}

function settle($, lesson, note) {
  settled.add(lesson.mark)
  suggested = suggested.filter((one) => one !== lesson)
  editing = null
  lessonNote = note
  $.ui.invalidate('ui.render')
}

async function keep($, lesson, isForAll) {
  try {
    if ((await $.session.redact(lesson.text)) !== lesson.text) throw new Error('it looks like it holds a secret')
    const path = await lessonFile($, isForAll)
    const isThere = await $.fs.exists(path)
    const version = isThere ? (await $.fs.stat(path)).version : 0
    const content = withLesson(isThere ? await $.fs.read(path) : '', lesson.text)
    if (content !== null) {
      const { isSet } = await $.fs.write(path, content, { ifVersion: version })
      if (!isSet) throw new Error('the file changed just now, so try again')
    }
    settle($, lesson, `Kept in ${isForAll ? 'your own CLAUDE.md, for all projects' : 'CLAUDE.md of this project'}. New sessions read it.`)
  } catch (error) {
    lessonNote = `Not kept: ${clean(error.message, 160)}`
    $.ui.invalidate('ui.render')
  }
}

async function refuse($, lesson) {
  const marks = (await refused($)).filter((mark) => mark !== lesson.mark)
  await $.store.set(REFUSED, [...marks, lesson.mark].slice(-MAX_REFUSED))
  settle($, lesson, 'It will not be suggested again.')
}

const canAsk = () => lessons.heard().length >= ENOUGH

/** Asks a small model about what the person typed. Runs on a click only, and stores nothing. */
async function ask($) {
  if (isAsking || !canAsk()) return
  isAsking = true
  lessonNote = ''
  $.ui.invalidate('ui.render')
  const current = conversation
  const safe = []
  let note
  try {
    // A sentence that holds a secret is left out, not masked.
    for (const sentence of lessons.heard()) if ((await $.session.redact(sentence)) === sentence) safe.push(sentence)
    const { kept, request } = questionFor(safe)
    const reply = await $.model.complete({ ...request, model: ASKED_MODEL, maxTokens: 300, timeoutMs: 60_000 })
    if (current !== conversation) return
    const { input_tokens: read = 0, output_tokens: wrote = 0 } = reply.usage ?? {}
    const cost = ` It read ${kept.length} of your sentences and used ${read + wrote} tokens.`
    if (!reply.isAnswered) note = `Claude did not answer (${clean(reply.error ?? reply.reason, 60)}). Try again later.`
    else {
      const answers = answersIn(reply.text, kept)
      if (answers === null) note = `The answer could not be read.${cost}`
      else {
        const before = suggested.length
        learned = [...learned, ...answers]
        await suggest($)
        const added = Math.max(0, suggested.length - before)
        note = `${added === 0 ? 'Claude found nothing new.' : `Claude found ${added} more.`}${cost}`
      }
    }
  } catch (error) {
    note = `Claude could not be asked: ${clean(error.message, 120)}`
  }
  if (current !== conversation) return
  isAsking = false
  lessonNote = note
  $.ui.invalidate('ui.render')
}

function lessonRows($, elements, isTerminal) {
  const { Input } = elements
  const { say, chip, chips } = kit(elements, isTerminal)
  const dim = (text) => say(text, { color: SOFT, wrap: 'wrap' })
  const button = (key, label, onPress) => chip(key, label, onPress, { color: label === 'Never' ? SOFT : INK })
  return [
    ...(lessonNote ? [dim(lessonNote)] : []),
    ...(suggested.length > 0 ? [dim('So that you need not say it again. Keep it for:')] : lessonNote ? [] : [dim('Nothing to keep so far')]),
    ...suggested.slice(0, SHOWN).flatMap((lesson) => [
      editing === lesson.mark && Input
        ? Input({
            key: `lesson-text-${lesson.mark}`, value: lesson.text, submitLabel: 'done',
            onSubmit: (value) => {
              const text = value.replace(/\s+/g, ' ').trim()
              if (text && !isPlain(text)) lessonNote = 'That is too long, or holds hidden characters or an @ that would load a file.'
              else if (text) {
                lesson.text = text
                reworded.set(lesson.mark, text)
              }
              editing = null
              $.ui.invalidate('ui.render')
            },
          })
        : say(`★ ${lesson.text}`, { wrap: 'wrap' }),
      chips([
        button(`lesson-here-${lesson.mark}`, 'This project', () => keep($, lesson, false)),
        button(`lesson-all-${lesson.mark}`, 'All projects', () => keep($, lesson, true)),
        ...(Input ? [button(`lesson-edit-${lesson.mark}`, 'Edit', () => {
          editing = editing === lesson.mark ? null : lesson.mark
          $.ui.invalidate('ui.render')
        })] : []),
        button(`lesson-never-${lesson.mark}`, 'Never', () => refuse($, lesson)),
        dim(lesson.why),
      ]),
    ]),
    ...(canAsk() ? [chips(isAsking ? [dim('Claude is looking…')]
      : [button('lesson-ask', 'Ask Claude', () => ask($)), dim('finds more in what you typed, for a few tokens')])] : []),
    ...(suggested.length > SHOWN ? [dim(`${suggested.length - SHOWN} more after these`)] : []),
  ]
}

async function lessonsCommand($, value) {
  if (value === 'off' || value === 'on') {
    await $.store.set('isLessonsOff', value === 'off')
    await suggest($)
    if (value === 'off' && picked === LESSONS) picked = null
    draw($)
    return { text: value === 'off' ? 'No more lessons are suggested. To turn them on again: /work-map lessons on' : 'Lessons are suggested again.' }
  }
  await suggest($)
  if (suggested.length === 0 && !canAsk()) {
    return { text: 'Nothing to keep so far. A lesson is a rule you type ("Always use pnpm"), a correction ("No, use the helper"), a request you make twice, or a command that needed another form.' }
  }
  playing = null
  isAgentView = false
  picked = LESSONS
  isLessonSaid = true
  await show($)
  return {}
}

function hear($, source) {
  heard.add(source)
  draw($)
}

async function rows($, agentId, last) {
  const found = await $.session.messages(agentId === undefined ? { last } : { agentId, last })
  return Array.isArray(found) ? found : []
}

async function readRows($, last) {
  const working = [...agents].filter(([, agent]) => agent.item !== undefined).map(([id]) => id)
  for (const agentId of [undefined, ...working]) {
    const found = await rows($, agentId, last)
    reader.read(found, agentId, Date.now(), isFollowed, agents.get(agentId)?.item)
  }
  warn($)
}

/** Brings the map up to date. A failed read is made up for by the next one. */
function follow($, last) {
  reading = reading.then(() => readRows($, last)).catch(() => {})
  return reading
}

// Stops by itself when nothing runs, or when nobody looks or records.
function watch($) {
  if (isWatching || !(isOpen || recording) || !map.isBusy()) return
  isWatching = true
  $.clock.after(READ_MS, async () => {
    await follow($, isFollowed ? NEWEST : WHOLE_TURN)
    isWatching = false
    isFollowed = (isOpen || recording !== null) && map.isBusy()
    if (isFollowed) draw($)
  })
}

/** What an agent was asked to do, from Claude Code's list of agents. */
async function nameAgent($, id, agent) {
  try {
    const found = (await $.agent.list()).find((other) => other.id === id)
    if (!found) return
    agent.label = agent.kept = clean(found.type)
    // Without an answer from the secret filter, the type is all that is shown.
    if (found.description) agent.label = mask(await $.session.redact(clean(found.description, 400)))
  } catch {
    // It stays "agent".
  }
}

function startOver($) {
  map.reset()
  agents.clear()
  asked.clear()
  answered.clear()
  session = remembered()
  reader.reset()
  proof.reset()
  isAf = false
  opened = null
  picked = null
  hinted.clear()
  lastHint = ''
  forgetLessons()
  if (recording) startRecording()
  draw($)
}

/** Areas nothing was heard about after a whole turn, so nobody reads them as empty. */
const silent = () => (hasFinishedTurn && !heard.has('notes') ? ['hooks', 'memory'] : [])

function sources() {
  const rows = Object.entries(SOURCES).map(([key, name]) => `${heard.has(key) ? '✓' : '·'} ${name}`)
  return [
    'Heard from Claude Code so far (✓) or not yet (·):',
    '✓ Tool calls, agents and turns',
    ...rows,
    'A source can be missing because nothing happened, or because your organization turns it off for plugins.',
    'Never reported: a hook that adds nothing for Claude to read, what Claude thinks, and your real bill (cost is an estimate).',
    'Routing is shown when Claude uses the Youcisla Swarm router. Claude choosing a skill by itself leaves no trace of the others it considered.',
  ].join('\n')
}

// Keeps the seconds moving. It stops by itself when nothing runs.
function tick($) {
  if (isTicking || !isOpen || playing || !map.isBusy()) return
  isTicking = true
  $.clock.after(TICK_MS, () => {
    isTicking = false
    if (!isOpen || playing || !map.isBusy()) return
    $.ui.invalidate('ui.render')
    tick($)
  })
}

async function show($) {
  isOpen = true
  hasOpened = true
  await $.ui.open({ id: PANE, title: TITLE, columns: 48 })
  draw($)
}

/** Opens the map without being asked, unless the person turned that off. */
async function openByItself($) {
  if (hasOpened || isOpen || (await $.store.get('isAutoOff')) === true) return
  await show($)
}

async function auto($, choice) {
  if (choice === 'on' || choice === 'off') await $.store.set('isAutoOff', choice === 'off')
  return (await $.store.get('isAutoOff')) === true
    ? 'The map stays closed when a session starts. /work-map opens it, and /work-map auto on brings this back.'
    : 'The map opens by itself when a session starts. Turn that off with /work-map auto off'
}

function startRecording() {
  const now = Date.now()
  const suffix = Math.random().toString(36).slice(2, 6)
  recording = { key: `${PREFIX}${now}:${suffix}`, data: createRecording(now), saved: 0, isCutSaved: false }
}

// Writes what is new, once a turn. Names are masked again before they leave memory.
async function save($) {
  const current = recording
  if (!current || (current.data.events.length === current.saved && current.data.isCut === current.isCutSaved)) return
  const from = current.saved
  // Copy first: events that arrive while this waits belong to the next save.
  const data = { ...current.data, events: current.data.events.map((event) => [...event]) }
  await redactNames(data, from, (text) => $.session.redact(text))
  // Deleted or switched off meanwhile: do not bring it back.
  if (recording !== current) return
  try {
    await $.store.set(current.key, data)
    data.events.forEach((event, i) => (current.data.events[i] = event))
    current.saved = data.events.length
    current.isCutSaved = data.isCut
    for (const key of (await recordings($)).slice(MAX_RECORDINGS)) await $.store.delete(key)
  } catch (error) {
    recording = null
    $.ui.log(`work map: recording stopped, ${error.message}`)
  }
}

/** Keys of the saved recordings, newest first. */
async function recordings($) {
  const startedAt = (key) => Number(key.split(':')[1])
  return (await $.store.keys()).filter((key) => key.startsWith(PREFIX)).sort((a, b) => startedAt(b) - startedAt(a))
}

async function list($) {
  await save($)
  listed = await recordings($)
  if (listed.length === 0) return 'No recordings yet. Start with /work-map record on'
  const rows = []
  for (const [i, key] of listed.entries()) {
    const isNow = recording?.key === key ? ' (recording now)' : ''
    const data = await $.store.get(key)
    rows.push(`${i + 1}. ${data ? summary(data) : 'deleted'}${isNow}`)
  }
  return rows.join('\n')
}

/** The recording behind a number, as last listed. */
async function find($, number) {
  if (number === 'demo') return { key: null, data: sample(Date.now()).recording }
  if (listed.length === 0) await list($)
  const key = listed[Number(number) - 1]
  const data = key && (await $.store.get(key))
  return data ? { key, data } : null
}

async function exportPage($, number) {
  const found = await find($, number)
  if (!found) return 'There is no such recording. See /work-map list'
  const name = fileName(found.data)
  await $.fs.write(name, page(found.data))
  return `Saved ${name} in this folder. It opens in any browser and holds the same names as the recording.`
}

/** A picture of this session, or of a recording, that holds numbers and fixed words only. */
async function share($, number) {
  const found = number === undefined ? null : await find($, number)
  if (number !== undefined && !found) return 'There is no such recording. See /work-map list'
  const shown = found ? replay(found.data) : { map: map.get(), now: Date.now() }
  if (shown.map.turn.since === null) return 'Nothing to share yet. Try again after Claude has done some work.'
  const name = shareName(found?.data.startedAt ?? Date.now())
  await $.fs.write(name, sharePage(shown.map, shown.now))
  return `Saved ${name} in this folder. Open it in a browser and press "Save picture". It shows counts and times, never a file name, a command or a prompt.`
}

/** A recording by number, the sample, or this conversation up to now. Null when there is nothing. */
async function chosen($, number) {
  if (number !== undefined) return (await find($, number))?.data ?? null
  if (map.isBusy()) await follow($, WHOLE_TURN)
  return map.get().turn.since === null ? null : session
}

const NOTHING = 'Nothing to show yet. Try again after Claude has done some work, or see it with a made-up session: '

async function recap($, first, second) {
  const isSaved = first === 'save'
  const number = isSaved ? second : first
  const data = await chosen($, number)
  if (!data) return number === undefined ? `${NOTHING}/work-map recap demo` : 'There is no such recording. See /work-map list'
  const now = data === session ? Date.now() - data.startedAt : undefined
  if (!isSaved) return recapText(data, now)
  const name = fileName(data).replace('work-map', 'session-recap').replace('.html', '.md')
  let safe
  try {
    safe = await $.session.redact(recapMarkdown(data, now))
  } catch {
    return 'The recap could not be checked for secrets, so it was not saved.'
  }
  await $.fs.write(name, safe)
  return `Saved ${name} in this folder. It names the files that changed, so read it before you post it.`
}

async function gif($, number) {
  const data = await chosen($, number)
  if (!data) return number === undefined ? `${NOTHING}/work-map gif demo` : 'There is no such recording. See /work-map list'
  const name = gifName(data.startedAt)
  await $.fs.write(name, gifPage(data))
  return `Saved ${name} in this folder. Open it in a browser and press "Save GIF". It shows counts and times, never a file name, a command or a prompt.`
}

/** Keeps how an agent's answer starts, for the agents view only. */
async function remember($, item, answer) {
  const start = clean(answer, 400)
  if (!start) return
  const safe = await $.session.redact(start).then((text) => mask(text, 160), () => 'hidden, it could not be checked for secrets')
  // A new conversation has begun meanwhile.
  if (!asked.has(item)) return
  answered.set(item, safe)
  draw($)
}

async function record($, choice) {
  if (choice === 'on') {
    if (!recording) startRecording()
    await $.store.set('isRecording', true)
    draw($)
    return 'Recording is on, in new sessions too. It keeps names, times and results on this computer. Stop with /work-map record off'
  }
  if (choice === 'off') {
    await save($)
    recording = null
    await $.store.set('isRecording', false)
    draw($)
    return 'Recording is off. Saved recordings stay until you delete them.'
  }
  return `Recording is ${recording ? 'on' : 'off'}.`
}

async function remove($, which) {
  if (which !== 'all' && !(Number(which) >= 1)) return 'Say which: /work-map delete 1, or /work-map delete all'
  let keys
  if (which === 'all') {
    keys = await recordings($)
  } else {
    // A number means nothing before the person has seen the list.
    if (listed.length === 0) return `Pick a number, then delete it:\n${await list($)}`
    const key = listed[Number(which) - 1]
    keys = key ? [key] : []
  }
  // Forget what is in memory too, and keep recording from here.
  if (recording && (which === 'all' || keys.includes(recording.key))) startRecording()
  for (const key of keys) await $.store.delete(key)
  listed = []
  return keys.length === 0 ? 'Nothing to delete.' : `Deleted ${keys.length} ${keys.length === 1 ? 'recording' : 'recordings'}.`
}

// Names come from the list of commands, so this asks once for each skill.
async function checkSharedName($, name) {
  const places = new Set()
  for (const command of await $.command.list()) {
    if (skillName(command.name) !== name) continue
    places.add(command.plugin ?? { user: 'your own files', mcp: 'an MCP server' }[command.source] ?? command.source)
  }
  if (places.size > 1) {
    map.sharedName(name, [...places].map((place) => clean(place)))
    draw($)
  }
}

/** Is `version` this release or a later one? */
function isSince(version, [major, minor, patch]) {
  const [a, b, c] = version.split(/[.-]/).map(Number)
  return a !== major ? a > major : b !== minor ? b > minor : c >= patch
}

/** What each agent did, for the list under the map. */
function agentRows(replayed, now) {
  const data = replayed ? { ...replayed.data, events: replayed.data.events.slice(0, replayed.at) } : session
  const at = replayed ? now : Date.now() - session.startedAt
  return agentLines(crew(data, at, replayed ?? { asked, answered }), at)
}

function controls($, { Box, Text, Button }) {
  const isUsed = isAgentView || (playing ? playing.data.events.some((event) => event[3] === 'agents') : map.get().cells.agents.count > 0)
  const other = isUsed
    ? [Button({
        key: 'view', label: isAgentView ? 'Show the map' : 'Show the agents', hotkey: 'a', plain: true,
        onPress: () => {
          isAgentView = !isAgentView
          $.ui.invalidate('ui.render')
        },
      })]
    : []
  const hint = lastHint ? [Text({ dimColor: true, wrap: 'truncate', children: [`Hint to Claude: ${lastHint}`] })] : []
  if (!playing) return [...other, ...hint, ...(recording ? [Text({ dimColor: true, children: ['● Recording'] })] : [])]
  const last = playing.data.events.length
  const go = (key, label, hotkey, at) =>
    Button({
      key, label, hotkey, plain: true,
      onPress: () => {
        if (playing) Object.assign(playing, { at: Math.min(last, Math.max(0, at(playing.at))), isRunning: false })
        $.ui.invalidate('ui.render')
      },
    })
  return [
    Text({ bold: true, wrap: 'truncate', children: [`Replay: ${playing.title}`] }),
    Box({
      flexDirection: 'row',
      columnGap: 2,
      children: [
        Button({
          key: 'play', label: playing.isRunning ? 'Pause' : 'Play', hotkey: 'p', plain: true,
          onPress: () => {
            if (!playing) return
            playing.isRunning = !playing.isRunning
            if (playing.isRunning) {
              if (playing.at >= last) playing.at = 0
              play($)
            }
            $.ui.invalidate('ui.render')
          },
        }),
        go('first', 'Start', 's', () => 0),
        go('back', 'Back', 'b', (at) => at - 1),
        go('next', 'Next', 'n', (at) => at + 1),
        go('last', 'End', 'e', () => last),
        Button({
          key: 'live', label: 'Live', hotkey: 'l', plain: true,
          onPress: () => {
            playing = null
            $.ui.invalidate('ui.render')
          },
        }),
      ],
    }),
    Text({ dimColor: true, children: [`Event ${playing.at} of ${last}`] }),
    ...other,
  ]
}

export function register(on) {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    isHintsOff = (await $.store.get('isHintsOff')) === true
    finishing = (await $.store.get('finish')) ?? finishing
    canScrollPart = await $.session.version().then(({ version }) => isSince(version, SCROLLS_PART), () => false)
    try {
      await $.command.register({
        name: 'work-map',
        description: 'Show or hide a live map of what Claude is doing, recap the session, or record and replay it',
        argumentHint: '[lessons|hints|finish|recap|agents|gif|demo|auto|record|list|replay|compare|export|share|sources|delete]',
        immediate: true,
      })
      if ((await $.store.get('isRecording')) === true) startRecording()
      // The desktop app and VS Code connect later: see session.attach.
      if ((await $.session.surfaces()).length > 0) await openByItself($)
    } catch (error) {
      $.ui.log(`work map: ${error.message}`)
    }
    return started
  })

  on('session.attach', async ($, e, next) => {
    const attached = await next(e)
    if (['terminal', 'desktop', 'vscode'].includes(e.surface)) {
      await openByItself($).catch((error) => $.ui.log(`work map: ${error.message}`))
    }
    return attached
  })

  on('command.run', { command: 'work-map' }, async ($, e) => {
    const [action, first, second] = (e.args ?? '').trim().split(/\s+/)
    if (action === 'auto') return { text: await auto($, first) }
    if (action === 'record') return { text: await record($, first) }
    if (action === 'list') return { text: await list($) }
    if (action === 'sources') return { text: sources() }
    if (action === 'export') return { text: await exportPage($, first ?? 1) }
    if (action === 'share') return { text: await share($, first) }
    if (action === 'delete') return { text: await remove($, first) }
    if (action === 'recap') return { text: await recap($, first, second) }
    if (action === 'hints') return { text: await hints($, first) }
    if (action === 'finish') return { text: await finish($, first) }
    if (action === 'lessons') return lessonsCommand($, first)
    if (action === 'gif') return { text: await gif($, first) }
    if (action === 'agents') {
      isAgentView = true
      await show($)
      return {}
    }
    if (action === 'demo') {
      const { recording: data, ...said } = sample(Date.now())
      playing = { data, ...said, title: 'a made-up session', at: 0, isRunning: true }
      isAgentView = false
      await show($)
      play($)
      return {}
    }
    if (action === 'replay') {
      const found = await find($, first ?? 1)
      if (!found) return { text: 'There is no such recording. See /work-map list' }
      playing = { data: found.data, title: summary(found.data), at: found.data.events.length, isRunning: false }
      await show($)
      return {}
    }
    if (action === 'compare') {
      const [a, b] = [first ?? '2', second ?? '1']
      const [left, right] = [await find($, a), await find($, b)]
      if (!left || !right) return { text: 'Give two recordings from /work-map list' }
      return { text: compare(left.data, right.data, a, b) }
    }
    if (action) return { text: USAGE }
    if (isOpen) {
      isOpen = false
      playing = null
      isAgentView = false
      await $.ui.close({ id: PANE })
      return {}
    }
    await show($)
    return {}
  })

  on('ui.close', async ($, e, next) => {
    const closed = await next(e)
    if (e.id === PANE) {
      isOpen = false
      playing = null
      isAgentView = false
      picked = null
      // Said once, to the person who closes the map for the first time.
      if (e.origin.kind === 'person' && (await $.store.get('isHintShown')) !== true) {
        await $.store.set('isHintShown', true)
        $.ui.toast('The map opens again in your next session. To stop that: /work-map auto off')
      }
    }
    return closed
  })

  on('ui.render', { component: 'Pane' }, async ($, e, next) => {
    if (e.requestId !== PANE) return next(e)
    // A reload of the plugin keeps the pane but starts this file afresh.
    isOpen = true
    const elements = $.ui.resolve(e)
    const shown = playing ? replay(playing.data, playing.at) : { map: map.get(), now: Date.now() }
    const details = playing ? null : { has: (id) => reader.detail(id) !== undefined, press: (id) => toggle($, id), open: opened }
    try {
      if (isAgentView) {
        const data = playing ? { ...playing.data, events: playing.data.events.slice(0, playing.at) } : session
        const now = playing ? shown.now : Date.now() - session.startedAt
        lastDrawn = agentPane(elements, e, crew(data, now, playing ?? { asked, answered }), now, controls($, elements))
      } else {
        const picker = {
          choice: picked, page: listPage, canScrollPart,
          pick: (choice) => {
            picked = picked === choice ? null : choice
            listPage = 0
            opened = null
            lessonNote = ''
            editing = null
            $.ui.invalidate('ui.render')
          },
          turn: (to) => {
            listPage = to
            $.ui.invalidate('ui.render')
          },
          // The agents have more to tell than their steps on the map.
          // Offered when Claude is done, and not taken away while they are open.
          lessons: playing || (map.isBusy() && picked !== LESSONS) ? null : { count: suggested.length, canAsk: canAsk() && !isLessonsOff, rows: picked === LESSONS ? lessonRows($, elements, e.surface === 'terminal') : [] },
          extra: picked === 'agents' ? agentRows(playing, shown.now) : [],
        }
        lastDrawn = pane(elements, e, shown.map, shown.now, controls($, elements), playing ? [] : silent(), details, picker)
      }
    } catch (error) {
      // An empty pane would look as if the map went away.
      $.ui.log(`work map: ${error.message}`, { to: 'debug' })
    }
    return lastDrawn ?? next(e)
  })

  on('classic.SessionStart', { source: ['clear', 'resume', 'fork'] }, async ($, e, next) => {
    await save($)
    startOver($)
    return next(e)
  })

  // Also how `/clear` arrives where an organization turns the event above off.
  on('session.end', async ($, e, next) => {
    await save($)
    if (e.reason === 'clear') startOver($)
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      if (!reader.isKnown()) await rows($, undefined, WHOLE_TURN).then((old) => reader.skip(old), () => {})
      map.turnStarted(Date.now())
      warned = null
      isFollowed = isOpen || recording !== null
    } else {
      const agent = agents.get(e.agentId) ?? { label: 'agent', kept: 'agent' }
      if (!agents.has(e.agentId)) await nameAgent($, e.agentId, agent)
      if (agent.item === undefined) agent.item = map.begin({ area: 'agents', ...agent }, Date.now())
      asked.set(agent.item, agent.label)
      agents.set(e.agentId, agent)
    }
    draw($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await follow($, WHOLE_TURN)
    reader.close(e.agentId, Date.now())
    if (e.agentId === undefined) {
      map.turnEnded(Date.now())
      hasFinishedTurn = true
      await save($)
      // Not awaited: the answer is on the screen already.
      suggest($).then(() => {
        tellLessons($)
        draw($)
      }, () => {})
    } else {
      const agent = agents.get(e.agentId)
      if (agent) {
        // Not awaited, so the agent's answer reaches Claude without waiting for this.
        remember($, agent.item, e.answer).catch(() => {})
        map.end(agent.item, e.reason !== 'error' && e.reason !== 'refusal', Date.now())
        agent.item = undefined
      }
    }
    isFollowed = isFollowed && map.isBusy()
    draw($)
    return next(e)
  })

  // Claude wants to stop. Another hook's answer goes first.
  on('classic.Stop', async ($, e, next) => {
    const said = await next(e)
    if (said?.block || said?.preventContinuation) return said
    const back = await held($, e).catch(() => null)
    if (!back) return said
    $.ui.log(`finish held: ${back.why}`)
    return { ...said, block: back.text }
  })

  // The start of a long session is about to be shortened, so this is a good moment.
  on('session.compact', async ($, e, next) => {
    if (e.agentId === undefined) {
      isLessonSaid = false
      await suggest($).then(() => tellLessons($), () => {})
    }
    return next(e)
  })

  // Hears what the person typed. The text itself always goes its way unchanged, and
  // sometimes a hint about skills goes beside it.
  on('prompt.submit', async ($, e, next) => {
    // Only a new message of the person starts a new count. Otherwise the check could go on forever.
    if (TYPED.has(e.origin?.kind) && e.turnId === undefined) {
      proof.reset()
      isAf = skillName(e.command?.name) === 'af'
    }
    let found = []
    try {
      found = hintsFor(e)
    } catch {
      // A hint is never worth a prompt.
    }
    const sent = await next(found.length > 0 ? { ...e, context: [...(e.context ?? []), hintFor(found)] } : e)
    if (!sent?.drop && e.turnId === undefined) {
      for (const [name] of found) hinted.add(name)
      lastHint = found.map(([name]) => name).join(', ')
    }
    if (TYPED.has(e.origin?.kind) && !e.command && !e.isMeta && !sent?.drop) lessons.said(e.text)
    return sent
  })

  on('skill.prompt', async ($, e, next) => {
    const name = skillName(e.skill)
    const isNew = !map.get().skills.includes(name)
    // See the call that asked for it first, so the two count as one.
    await follow($, NEWEST)
    map.skillLoaded(name, Date.now())
    hear($, 'skills')
    // Not awaited, so the skill loads without waiting for the answer.
    if (isNew) checkSharedName($, name).catch(() => {})
    return next(e)
  })

  // Claude Code tells the person that it waits for them. The answer is not reported.
  on('classic.Notification', async ($, e, next) => {
    if (e.notification_type === 'permission_prompt') {
      map.mark('safety', 'waited for your approval', true, Date.now())
      hear($, 'asks')
    }
    return next(e)
  })

  // Text Claude Code adds for Claude by itself: hooks' output and memories.
  on('prompt.attachment', async ($, e, next) => {
    if (e.origin?.kind === 'hook') map.mark('hooks', clean(e.origin.event), true, Date.now())
    else if (/memor/.test(e.type)) map.mark('memory', 'notes added for Claude', true, Date.now())
    hear($, 'notes')
    return next(e)
  })

  on('prompt.context', async ($, e, next) => {
    const count = e.instructionFiles?.length ?? 0
    if (count > 0) map.mark('memory', `${count} instruction ${count === 1 ? 'file' : 'files'} read`, true, Date.now())
    hear($, 'notes')
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    if (e.changed.includes('context') || e.changed.includes('cost')) {
      map.measured(e.context.tokens, e.cost?.usd, Date.now(), e.context.percent)
      hear($, 'usage')
    }
    return next(e)
  })
}
