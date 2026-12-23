// Work map tests that need only Node: node --test tests/workmap.test.mjs
// hooks/workmap/workmap.test.ts runs the same module inside Claude Code's own kit.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { describe, honeycomb, lines, pane } from '../hooks/workmap/draw.js'
import { MAX_EVENTS, append, compare, createRecording, mask, redactNames, replay } from '../hooks/workmap/recording.js'
import { AREAS, classify, clean, createMap } from '../hooks/workmap/state.js'

const bash = (command, description) => classify({ tool: 'Bash', command, description })

test('every tool call lands in one area', () => {
  const cases = [
    [{ tool: 'Read', file_path: '/w/app/cart.py' }, 'read', 'cart.py'],
    [{ tool: 'Edit', file_path: 'C:\\w\\cart.py' }, 'edit', 'cart.py'],
    [{ tool: 'Grep', pattern: 'secret' }, 'read', 'Grep'],
    [{ tool: 'Read', file_path: '/p/skills/core/verify-first/SKILL.md' }, 'skills', 'verify-first'],
    [{ tool: 'Skill', skill: 'youcisla-swarm:verify-first' }, 'skills', 'verify-first'],
    [{ tool: 'WebFetch', url: 'https://me:pw@example.com/a?token=1' }, 'web', 'example.com'],
    [{ tool: 'WebFetch', url: 'not a url' }, 'web', 'page'],
    [{ tool: 'mcp__github__list_issues' }, 'apps', 'github: list_issues'],
    [{ tool: 'mcp__playwright__click' }, 'web', 'playwright: click'],
    [{ tool: 'TodoWrite' }, 'plan', 'TodoWrite'],
    [{ tool: 'SomethingNew' }, 'plan', 'SomethingNew'],
  ]
  for (const [event, area, label] of cases) {
    const found = classify(event)
    assert.deepEqual([found.area, found.label], [area, label])
  }
})

test('commands that check work are told apart from the rest', () => {
  for (const command of ['pytest -q', 'cd app && npm run test', 'python -m pytest tests', 'npx tsc --noEmit',
    'python scripts/check.py --fast', 'cargo clippy', './gradlew test', '/usr/bin/ruff check .']) {
    assert.equal(bash(command).area, 'checks', command)
  }
  for (const command of ['ls', 'cat pytest.ini', 'npm install jest-dom', 'git log', 'npm run build', 'echo contest']) {
    assert.equal(bash(command).area, 'shell', command)
  }
})

test('a label never carries a secret from the command line', () => {
  assert.equal(bash('TOKEN=abc123 curl -H "x: secret" https://a.b').label, 'curl')
  assert.equal(bash('ls -la', 'List files').label, 'List files')
  assert.equal(clean('a\u001b[31m\u202eb'), 'a [31m b')
  assert.equal(Array.from(clean('x'.repeat(99))).length, 48)
})

test('edits are counted until a check passes', () => {
  const map = createMap()
  const run = (area, isOk = true) => map.end(map.begin({ area, label: 'x' }, 0), isOk, 10)
  run('edit')
  run('edit')
  run('edit', false)
  assert.equal(map.get().edits, 2)
  run('checks', false)
  assert.equal(map.get().edits, 2, 'a failed check proves nothing')
  assert.ok(lines(map.get(), 0).some(([text]) => text === '2 edits since the last passing check'))
  run('checks')
  assert.equal(map.get().edits, 0)
  assert.equal(map.get().cells.checks.failed, 1)
  map.turnStarted(20)
  assert.equal(map.get().cells.checks.failed, 0, 'a new message clears old failures')
})

test('a call that outlives a reset changes nothing', () => {
  const map = createMap()
  const id = map.begin({ area: 'shell', label: 'x' }, 0)
  map.reset()
  map.end(id, true, 5)
  assert.equal(map.get().cells.shell.running, 0)
  assert.equal(map.get().recent.length, 0)
})

test('memory and drawing size stay flat in a long session', () => {
  const map = createMap()
  for (let i = 0; i < 20_000; i++) {
    map.end(map.begin({ area: AREAS[i % AREAS.length], label: `item ${i}` }, i), i % 7 !== 0, i + 1)
  }
  for (let i = 0; i < 500; i++) {
    map.skillLoaded(`skill ${i}`, i)
    map.sharedName(`skill ${i}`, ['a', 'b'])
  }
  const { recent, trail, skills, running, unseen, shared } = map.get()
  assert.deepEqual([recent.length, trail.length, skills.length, running.size, unseen.size, shared.size], [5, 3, 50, 0, 10, 10])
  assert.ok(honeycomb(map.get()).length < 8_000)
})

test('the picture holds no text from a call', () => {
  const map = createMap()
  map.begin({ area: 'shell', label: '<script>alert(1)</script>' }, 0)
  assert.ok(!honeycomb(map.get()).includes('script'))
  assert.equal(describe(map.get()), 'Work map: Shell 1 (now)')
})

// A stand-in for Claude Code: records hooks and calls, and moves time by hand.
async function start(saved = {}, commands = []) {
  const hooks = {}
  const calls = { redraws: 0, open: 0, close: 0 }
  let timers = []
  let now = 0
  const element = (type) => (props) => ({ type, ...props })
  const $ = {
    clock: { after: (ms, run) => timers.push({ at: now + ms, run }) },
    command: { register: async () => {}, list: async () => commands },
    session: { redact: async (text) => text.replaceAll('hunter2', '[REDACTED]') },
    store: { get: async (key) => saved[key], set: async (key, value) => void (saved[key] = structuredClone(value)),
      delete: async (key) => void delete saved[key],
      keys: async () => Object.keys(saved),
    },
    ui: {
      open: async () => void calls.open++,
      close: async () => void calls.close++,
      invalidate: () => void calls.redraws++,
      log: (text) => assert.fail(text),
      resolve: ({ surface }) => ({
        Box: element('Box'), Text: element('Text'), Button: element('Button'), ...(surface === 'terminal' ? {} : { Svg: element('Svg') }),
      }),
    },
  }
  // A fresh copy of the module for each test: its state lives at the top of the file.
  const { register } = await import(`../hooks/workmap/register.js?${Math.random()}`)
  register((event, ...rest) => void (hooks[event] = rest.at(-1)))
  const fire = (event, e = {}, next = async () => ({})) => hooks[event]($, e, next)
  const advance = (ms) => {
    const end = now + ms
    for (;;) {
      timers.sort((a, b) => a.at - b.at)
      if (!timers.length || timers[0].at > end) break
      const timer = timers.shift()
      now = timer.at
      timer.run()
    }
    now = end
  }
  await fire('session.start')
  const run = async (args) => (await fire('command.run', { args })).text
  const view = async () => JSON.stringify(await fire('ui.render', {
    requestId: 'work-map', surface: 'terminal', props: { bodyColumns: 48, placement: 'dock', scroll: { bodyRows: 40 } },
  }))
  return { run, view, fire, advance, calls, saved, pending: () => timers.length }
}

test('a closed map draws nothing and starts no timer', async () => {
  const app = await start()
  for (let i = 0; i < 100; i++) await app.fire('tool.call', { tool: 'Read', file_path: 'a' })
  app.advance(60_000)
  assert.deepEqual(app.calls, { redraws: 0, open: 0, close: 0 })
  assert.equal(app.pending(), 0)
})

test('an open map groups a burst into few drawings and then rests', async () => {
  const app = await start()
  await app.fire('command.run', { args: '' })
  app.advance(1000)
  const before = app.calls.redraws
  for (let i = 0; i < 500; i++) await app.fire('tool.call', { tool: 'Read', file_path: 'a' })
  app.advance(1000)
  assert.ok(app.calls.redraws - before <= 2, `${app.calls.redraws - before} drawings`)
  const rested = app.calls.redraws
  app.advance(3_600_000)
  assert.equal(app.calls.redraws, rested, 'an idle hour draws nothing')
  assert.equal(app.pending(), 0)
})

test('a running call redraws about once a second', async () => {
  const app = await start()
  await app.fire('command.run', { args: '' })
  let finish
  const call = app.fire('tool.call', { tool: 'Bash', command: 'sleep 60' }, () => new Promise((done) => (finish = done)))
  app.advance(60_000)
  assert.ok(app.calls.redraws >= 59 && app.calls.redraws <= 62, `${app.calls.redraws}`)
  finish({ result: 'ok' })
  await call
  app.advance(2000)
  assert.equal(app.pending(), 0)
})

test('results and errors pass through untouched', async () => {
  const app = await start()
  const result = { isError: true, result: 'boom' }
  assert.equal(await app.fire('tool.call', { tool: 'Bash', command: 'x' }, async () => result), result)
  await assert.rejects(app.fire('tool.call', { tool: 'Bash', command: 'x' }, async () => { throw new Error('stop') }), /stop/)
})

test('the map comes back only for someone who left it open', async () => {
  const app = await start()
  await app.fire('command.run', { args: '' })
  assert.equal(app.saved.isOpen, true)
  assert.equal((await start({ ...app.saved })).calls.open, 1)
  await app.fire('ui.close', { id: 'work-map', origin: { kind: 'person' } })
  assert.equal(app.saved.isOpen, false)
  assert.equal((await start({ ...app.saved })).calls.open, 0)
})

test('an agent shows its task while it works', async () => {
  const app = await start()
  const text = async () => JSON.stringify(await app.fire('ui.render', {
    requestId: 'work-map', surface: 'terminal', props: { bodyColumns: 48, placement: 'dock', scroll: { bodyRows: 40 } },
  }))
  await app.fire('agent.spawn', { description: 'Review the cart' }, async () => ({ agentId: 'a1' }))
  await app.fire('turn.start', { agentId: 'a1' })
  assert.match(await text(), /▸ Agents: Review the cart/)
  await app.fire('turn.complete', { agentId: 'a1', reason: 'answer' })
  assert.match(await text(), /✓ Agents: Review the cart/)
})

test('each seat gets a drawing that fits it', () => {
  const map = createMap()
  map.end(map.begin({ area: 'edit', label: 'cart.py' }, 0), true, 5)
  const make = (type) => (props) => ({ type, ...props })
  const draw = (surface, props) => JSON.stringify(
    pane({ Box: make('Box'), Text: make('Text'), Svg: surface === 'terminal' ? undefined : make('Svg') }, { surface, props }, map.get(), 10),
  )
  assert.match(draw('desktop', { bodyColumns: 48, placement: 'dock' }), /<svg/)
  assert.doesNotMatch(draw('desktop', { bodyColumns: 20, placement: 'widget' }), /<svg/)
  assert.match(draw('terminal', { bodyColumns: 48, placement: 'dock', scroll: { bodyRows: 40 } }), /borderStyle/)
  assert.doesNotMatch(draw('terminal', { bodyColumns: 48, placement: 'inline', scroll: { bodyRows: 10 } }), /borderStyle/)
})

const names = (saved) => Object.keys(saved).filter((key) => key.startsWith('recording:'))
const turn = async (app, ...tools) => {
  await app.fire('turn.start', {})
  for (const [event, result = { result: 'ok' }] of tools) await app.fire('tool.call', event, async () => result)
  await app.fire('turn.complete', { reason: 'answer' })
}

test('nothing is recorded until the person turns it on', async () => {
  const app = await start()
  await turn(app, [{ tool: 'Read', file_path: '/w/a.py' }])
  assert.deepEqual(app.saved, {})
  await app.run('record on')
  await turn(app, [{ tool: 'Read', file_path: '/w/a.py' }])
  assert.equal(names(app.saved).length, 1)
  await app.run('record off')
  const before = JSON.stringify(app.saved)
  await turn(app, [{ tool: 'Read', file_path: '/w/b.py' }])
  assert.equal(JSON.stringify(app.saved), before)
})

test('a secret planted in every place never reaches the disk', async () => {
  const secret = 'ghp_Sentinel0123456789abcdef'
  const app = await start()
  await app.run('record on')
  await turn(app,
    [{ tool: 'Bash', command: `TOKEN=${secret} curl -H ${secret} x`, description: `Use ${secret}` }],
    [{ tool: 'Bash', command: `/tmp/${secret}` }],
    [{ tool: 'Read', file_path: `/w/${secret}/${secret}.txt` }],
    [{ tool: 'WebFetch', url: `https://u:${secret}@${secret.replace('_', '-')}.example.com/${secret}` }],
    [{ tool: 'Grep', pattern: secret }, { isError: true, result: secret }],
    [{ tool: `mcp__x__${secret}`, key: secret }],
    [{ tool: 'Read', file_path: '/w/hunter2' }],
    [{ tool: 'Bash', command: 'ls', description: 'free text about a private matter' }],
  )
  await app.fire('agent.spawn', { description: `Try ${secret}`, subagentType: 'Explore' }, async () => ({ agentId: 'a' }))
  await app.fire('turn.start', { agentId: 'a', text: secret })
  await app.fire('turn.complete', { agentId: 'a', reason: 'answer' })
  await turn(app)
  const disk = JSON.stringify(app.saved)
  for (const word of ['entinel', 'hunter2', 'private matter']) assert.ok(!disk.toLowerCase().includes(word), word)
  assert.match(disk, /Explore/)
})

test('names are hidden when masking fails', async () => {
  const recording = createRecording(0)
  append(recording, 1, 'begin', 1, 'read', 'a.py', true, false)
  await redactNames(recording, 0, async () => { throw new Error('no') })
  assert.equal(recording.events[0][4], '[hidden]')
  assert.equal(mask('verify-first'), 'verify-first')
  assert.equal(mask('test_workmap_recording_replay.py'), 'test_workmap_recording_replay.py')
})

test('a recording stops at its limit and says so', async () => {
  const app = await start()
  await app.run('record on')
  for (let i = 0; i < MAX_EVENTS; i++) await app.fire('tool.call', { tool: 'Read', file_path: 'a.py' })
  await turn(app)
  await turn(app)
  const [key] = names(app.saved)
  assert.equal(app.saved[key].events.length, MAX_EVENTS)
  assert.ok(JSON.stringify(app.saved[key]).length < 200_000)
  assert.match(await app.run('list'), /cut at the limit \(recording now\)/)
})

test('only the ten newest recordings stay', async () => {
  const old = Object.fromEntries(Array.from({ length: 12 }, (_, i) => [`recording:${i + 1}:x`, createRecording(i + 1)]))
  const app = await start({ ...old, other: 1 })
  await app.run('record on')
  await turn(app)
  assert.equal(names(app.saved).length, 10)
  assert.equal(app.saved['recording:3:x'], undefined)
  assert.equal(app.saved.other, 1)
})

test('deleting works by number, and what is deleted stays deleted', async () => {
  const app = await start({ 'recording:1:x': createRecording(1), 'recording:2:x': createRecording(2) })
  assert.match(await app.run('delete 2'), /Pick a number/)
  assert.equal(names(app.saved).length, 2, 'no list was shown, so nothing is deleted')
  assert.equal(await app.run('delete 2'), 'Deleted 1 recording.')
  assert.deepEqual(names(app.saved), ['recording:2:x'])
  await app.run('record on')
  await turn(app, [{ tool: 'Read', file_path: 'a.py' }])
  assert.equal(await app.run('delete all'), 'Deleted 2 recordings.')
  await turn(app, [{ tool: 'Edit', file_path: 'b.py' }])
  assert.ok(!JSON.stringify(app.saved).includes('a.py'))
})

test('a replay rebuilds the same map every time', () => {
  const recording = createRecording(1000)
  const live = createMap((now, ...event) => append(recording, now, ...event))
  live.turnStarted(1000)
  live.skillLoaded('verify-first', 1001)
  const a = live.begin({ area: 'edit', label: 'a.py' }, 1002)
  const b = live.begin({ area: 'checks', label: 'pytest' }, 1003, false)
  live.end(b, false, 1500)
  live.end(a, true, 1600)
  live.turnEnded(1700)
  const { map } = replay(recording)
  assert.deepEqual(map, replay(JSON.parse(JSON.stringify(recording))).map)
  assert.deepEqual([map.cells, map.recent, map.trail, map.skills, map.edits],
    [live.get().cells, live.get().recent, live.get().trail, live.get().skills, live.get().edits])
  assert.equal(replay(recording, 4).map.running.size, 2)
})

test('comparing names the first step that differs', () => {
  const make = (...list) => {
    const recording = createRecording(0)
    const map = createMap((now, ...event) => append(recording, now, ...event))
    list.forEach(([area, label, isOk, isMain = true], i) => map.end(map.begin({ area, label }, i, isMain), isOk, i + 1))
    return recording
  }
  const a = make(['read', 'a.py', true], ['checks', 'pytest', true])
  const b = make(['read', 'a.py', true], ['read', 'z.py', true, false], ['checks', 'pytest', false])
  assert.match(compare(a, a, '2', '1'), /same 2 steps/)
  const text = compare(a, b, '2', '1')
  assert.match(text, /first difference is step 2:\n {2}2 {2}Checks: pytest, ok\n {2}1 {2}Checks: pytest, failed/)
  assert.match(text, /Read {2}1 → 2/)
})

test('the pane steps through a recording and returns to live', async () => {
  const app = await start()
  await app.run('record on')
  await turn(app, [{ tool: 'Edit', file_path: 'a.py' }])
  await app.run('replay 1')
  assert.match(await app.view(), /Event 4 of 4/)
  const press = async (key) => {
    const found = JSON.stringify(await app.view()).includes(key)
    assert.ok(found, key)
    const tree = await app.fire('ui.render', { requestId: 'work-map', surface: 'terminal', props: { scroll: { bodyRows: 40 } } })
    const buttons = tree.children.flatMap((child) => child.children).filter((child) => child?.type === 'Button')
    buttons.find((button) => button.key === key).onPress()
  }
  await press('back')
  await press('back')
  assert.match(await app.view(), /▸ Edit: a\.py/)
  await press('live')
  assert.doesNotMatch(await app.view(), /Event/)
  assert.match(await app.view(), /● Recording/)
})

test('a skill whose text never arrives is named with the reason', async () => {
  const app = await start()
  const load = () => app.fire('skill.prompt', { skill: 'youcisla-swarm:verify-first' })
  await app.fire('tool.call', { tool: 'Skill', skill: 'verify-first' }, async () => ({ isError: true }))
  assert.match(await app.view(), /verify-first: skill text not seen loading \(the call failed or was refused\)/)
  await app.fire('tool.call', { tool: 'Skill', skill: 'verify-first' })
  assert.match(await app.view(), /not seen loading \(Claude Code did not report it\)/)
  await app.fire('tool.call', { tool: 'Skill', skill: 'verify-first' }, async () => (await load(), {}))
  assert.doesNotMatch(await app.view(), /not seen loading/)
  await app.fire('tool.call', { tool: 'Read', file_path: '/s/plan-first/SKILL.md' })
  assert.match(await app.view(), /Skills: verify-first, plan-first/)
})

test('two skills with one name are pointed out', async () => {
  const app = await start({}, [
    { name: 'youcisla-swarm:verify-first', source: 'plugin', plugin: 'youcisla-swarm' },
    { name: 'verify-first', source: 'user' },
    { name: 'plan-first', source: 'user' },
  ])
  await app.fire('skill.prompt', { skill: 'plan-first' })
  await app.fire('skill.prompt', { skill: 'verify-first' })
  await new Promise((done) => setTimeout(done))
  const view = await app.view()
  assert.match(view, /More than one skill is named verify-first: youcisla-swarm, your own files/)
  assert.doesNotMatch(view, /named plan-first/)
})
