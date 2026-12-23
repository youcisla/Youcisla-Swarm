// Work map tests that need only Node: node --test tests/workmap.test.mjs
// hooks/workmap/workmap.test.ts runs the same module inside Claude Code's own kit.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { describe, honeycomb, lines, pane } from '../hooks/workmap/draw.js'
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
  for (const [event, area, label] of cases) assert.deepEqual(classify(event), { area, label })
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
  const { recent, trail, skills, running } = map.get()
  assert.deepEqual([recent.length, trail.length, skills.length, running.size], [5, 3, 50, 0])
  assert.ok(honeycomb(map.get()).length < 8_000)
})

test('the picture holds no text from a call', () => {
  const map = createMap()
  map.begin({ area: 'shell', label: '<script>alert(1)</script>' }, 0)
  assert.ok(!honeycomb(map.get()).includes('script'))
  assert.equal(describe(map.get()), 'Work map: Shell 1 (now)')
})

// A stand-in for Claude Code: records hooks and calls, and moves time by hand.
async function start(saved = {}) {
  const hooks = {}
  const calls = { redraws: 0, open: 0, close: 0 }
  let timers = []
  let now = 0
  const element = (type) => (props) => ({ type, ...props })
  const $ = {
    clock: { after: (ms, run) => timers.push({ at: now + ms, run }) },
    command: { register: async () => {} },
    store: { get: async (key) => saved[key], set: async (key, value) => void (saved[key] = value) },
    ui: {
      open: async () => void calls.open++,
      close: async () => void calls.close++,
      invalidate: () => void calls.redraws++,
      log: (text) => assert.fail(text),
      resolve: ({ surface }) => ({
        Box: element('Box'), Text: element('Text'), ...(surface === 'terminal' ? {} : { Svg: element('Svg') }),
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
  return { fire, advance, calls, saved, pending: () => timers.length }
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
  await app.fire('command.run')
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
  await app.fire('command.run')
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
  await app.fire('command.run')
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
