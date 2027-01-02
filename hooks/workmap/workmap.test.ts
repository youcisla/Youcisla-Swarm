// Runs the work map inside Claude Code's own test kit: claude plugin test
import { expect, mock, test } from 'claude-code/testing'
import { markOf } from './lessons.js'

const PANE = {
  plugin: 'youcisla-swarm',
  component: 'Pane',
  requestId: 'work-map',
  viewport: { columns: 160, rows: 50 },
  props: {
    title: 'Work map',
    isFocused: false,
    bodyColumns: 48,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

const DONE = { turnId: 't', reason: 'answer', answer: '', durationMs: 1, isAborted: false } as const

/** One row of the conversation, as Claude Code hands it to a plugin. */
const row = (id: string, tool: string, input: Record<string, unknown>, isError = false) => ({
  role: 'assistant' as const,
  text: '',
  toolUses: [{ tool_use_id: id, tool, input, text: isError ? 'no' : 'ok', ...(isError && { isError: true as const }) }],
})

test('the pane follows tool calls in every app', async ($, on) => {
  mock.clock(on)
  const rows: ReturnType<typeof row>[] = []
  on('session.messages', () => ({ value: rows }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))

  await $.turn.start({ text: 'hi', turnId: 't' })
  rows.push(row('1', 'Edit', { file_path: '/w/cart.py' }), row('2', 'Bash', { command: 'ls', description: 'List files' }, true))
  await $.turn.complete(DONE)

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    for (const text of [/✓/, /cart\.py/, /✗/, /List files/, surface === 'terminal' ? /1 edit since the last passing check/ : /Not checked yet/]) {
      expect(await ui.find({ type: 'Text', text })).toBeDefined()
    }
    if (surface !== 'terminal') expect(await ui.find({ type: 'Svg' })).toBeDefined()
    await ui.unmount()
  }
})

test('/work-map opens the pane, then closes it', async ($, on) => {
  mock.clock(on)
  const calls: string[] = []
  const saved = new Map<string, unknown>()
  on('store.get', ($, e) => ({ value: saved.get(e.key) }))
  on('store.set', ($, e) => {
    saved.set(e.key, e.value)
    return { value: undefined }
  })
  on('ui.open', ($, e) => {
    calls.push('open ' + e.id)
    return { value: { isPlaced: true } }
  })
  on('ui.close', ($, e) => {
    calls.push('close ' + e.id)
    return { value: undefined }
  })

  await $.command.run({ command: 'work-map', args: '' })
  await $.command.run({ command: 'work-map', args: '' })
  expect(calls).toEqual(['open work-map', 'close work-map'])
})

test('the session start registers the command and opens the map', async ($, on) => {
  mock.clock(on)
  mock.store(on, {})
  const names: string[] = []
  on('session.start', () => ({ cwd: '/w' }))
  on('session.surfaces', () => ({ value: ['terminal'] }))
  const opened: string[] = []
  on('ui.open', ($, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } }
  })
  on('command.register', ($, e) => {
    names.push(e.name)
    return { value: undefined }
  })
  await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/w' })
  expect(names).toEqual(['work-map'])
  expect(opened).toEqual(['work-map'])
})

test('the map opens when the desktop app connects, unless that is off', async ($, on) => {
  mock.clock(on)
  const store = new Map<string, unknown>([['isAutoOff', true]])
  on('store.get', ($, e) => ({ value: store.get(e.key) }))
  on('session.attach', ($, e) => ({ clientId: e.clientId }))
  const opened: string[] = []
  on('ui.open', ($, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } }
  })
  await $.session.attach({ surface: 'desktop', clientId: 'a' })
  expect(opened).toEqual([])
  store.set('isAutoOff', false)
  await $.session.attach({ surface: 'desktop', clientId: 'b' })
  expect(opened).toEqual(['work-map'])
})

test('a turn is recorded, listed, replayed and deleted', async ($, on) => {
  mock.clock(on)
  const saved = new Map<string, unknown>()
  on('store.get', ($, e) => ({ value: saved.get(e.key) }))
  on('store.keys', () => ({ value: [...saved.keys()] }))
  on('store.set', ($, e) => {
    saved.set(e.key, e.value)
    return { value: undefined }
  })
  on('store.delete', ($, e) => {
    saved.delete(e.key)
    return { value: undefined }
  })
  on('session.redact', ($, e) => ({ value: e.text }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  const rows: ReturnType<typeof row>[] = []
  on('session.messages', () => ({ value: rows }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  const run = (args: string) => $.command.run({ command: 'work-map', args })
  const count = () => [...saved.keys()].filter((key) => key.startsWith('recording:')).length

  await run('record on')
  await $.turn.start({ text: 'hi', turnId: 't' })
  rows.push(row('1', 'Read', { file_path: '/w/cart.py' }))
  await $.turn.complete(DONE)
  expect(count()).toBe(1)
  expect((await run('list')).text).toMatch(/^1\. .* 1 steps? \(recording now\)$/)

  await run('replay 1')
  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    await ui.press({ key: 'last' })
    await ui.press({ key: 'back' })
    expect(await ui.find({ type: 'Text', text: 'Event 3 of 4' })).toBeDefined()
    await ui.unmount()
  }
  await run('delete all')
  expect(count()).toBe(0)
})

test('a lesson is drawn in every app, and stored only after a click', async ($, on) => {
  const text = 'Run `pnpm test`, because `npm test` fails here'
  const mark = markOf(text)
  const rows: ReturnType<typeof row>[] = []
  const written: Record<string, unknown> = {}
  mock.clock(on)
  mock.store(on, {})
  mock.env(on, { HOME: '/home/me' })
  on('session.messages', () => ({ value: rows }))
  on('session.redact', ($, e) => ({ value: e.text }))
  on('fs.exists', () => ({ value: false }))
  on('fs.write', ($, e) => {
    written[e.path] = e.text
    return { value: { isSet: true, version: 1 } }
  })
  on('ui.toast', () => ({ value: undefined }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  await $.turn.start({ text: 'hi', turnId: 't' })
  rows.push(row('1', 'Bash', { command: 'npm test' }, true), row('2', 'Bash', { command: 'pnpm test' }))
  await $.turn.complete(DONE)
  await $.command.run({ command: 'work-map', args: 'lessons' })

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: `★ ${text}` })).toBeDefined()
    await ui.press({ key: `lesson-edit-${mark}` })
    expect(await ui.find({ type: 'Input' })).toBeDefined()
    await ui.press({ key: `lesson-edit-${mark}` })
    await ui.unmount()
  }
  expect(written).toEqual({})
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: `lesson-here-${mark}` })
  expect(Object.values(written)).toEqual([`## Lessons from sessions\n\n- ${text}\n`])
  expect(await ui.find({ type: 'Text', text: /^Kept in CLAUDE\.md of this project/ })).toBeDefined()
})

test('Claude can be asked for lessons in every app', async ($, on) => {
  mock.clock(on)
  mock.store(on, {})
  mock.env(on, { HOME: '/home/me' })
  const asked: string[] = []
  on('session.redact', ($, e) => ({ value: e.text }))
  on('fs.exists', () => ({ value: false }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('prompt.submit', ($, e) => ({ text: e.text }))
  on('model.complete', ($, e) => {
    asked.push(e.model)
    const text = JSON.stringify({ lessons: [2] })
    const usage = { input_tokens: 9, output_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }
    return { value: { isAnswered: true as const, text, usage } }
  })
  const typed = { origin: { kind: 'composer' as const }, wait: false }
  for (const text of ['please fix it', 'and show me the diff', 'thanks a lot']) await $.prompt.submit({ text, ...typed })
  await $.command.run({ command: 'work-map', args: 'lessons' })
  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ key: 'lesson-ask' })).toBeDefined()
    if (surface === 'terminal') await ui.press({ key: 'lesson-ask' })
    expect(await ui.find({ type: 'Text', text: '★ And show me the diff' })).toBeDefined()
    await ui.unmount()
  }
  expect(asked.length).toBe(1)
})

test('Claude gets a hint beside a prompt that fits a skill, and the text stays as typed', async ($, on) => {
  mock.clock(on)
  mock.store(on, {})
  const got: { text: string; context?: readonly string[] }[] = []
  on('prompt.submit', ($, e) => {
    got.push({ text: e.text, context: e.context })
    return { text: e.text, ...(e.context && { context: e.context }) }
  })
  const typed = { origin: { kind: 'composer' as const }, wait: false }
  const ask = 'Review my pull request before I merge it'
  for (const text of [ask, 'thanks, looks good', ask]) await $.prompt.submit({ text, ...typed })
  expect(got.map(({ text }) => text)).toEqual([ask, 'thanks, looks good', ask])
  expect(got[0].context?.join()).toMatch(/youcisla-swarm:review-a-change/)
  expect(got[1].context ?? []).toEqual([])
  expect((got[2].context ?? []).join().includes('review-a-change')).toBe(false)
})

test('an open pane shows a call while it runs', async ($, on) => {
  const clock = mock.clock(on)
  const saved = new Map<string, unknown>()
  on('store.set', ($, e) => {
    saved.set(e.key, e.value)
    return { value: undefined }
  })
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  const running = { tool_use_id: '1', tool: 'Bash', input: { command: 'sleep 60' } }
  let isRunning = false
  on('session.messages', () => ({ value: isRunning ? [{ role: 'assistant' as const, text: '', toolUses: [running] }] : [] }))

  await $.command.run({ command: 'work-map', args: '' })
  await $.turn.start({ text: 'hi', turnId: 't' })
  isRunning = true
  await clock.advance(1000)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /▸/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /sleep/ })).toBeDefined()
  await ui.unmount()
})

test('permission prompts, hooks and context use reach the pane', async ($, on) => {
  mock.clock(on)
  on('classic.Notification', () => ({}))
  on('prompt.attachment', ($, e) => ({ text: e.text }))
  on('session.measure', ($, e) => ({ changed: e.changed }))

  await $.classic.Notification({ message: 'x', notification_type: 'permission_prompt' })
  await $.prompt.attachment({ type: 'hook_context', text: 'x', origin: { kind: 'hook', event: 'Stop' } })
  for (const tokens of [1000, 6000]) {
    await $.session.measure({ context: { tokens, window: 200000 }, rateLimits: [], changed: ['context'] })
  }

  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /waited for your approval/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^Stop$/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /5\.0k more tokens/ })).toBeDefined()
  await ui.unmount()
})

test('Claude is sent back when it stops with edits that nothing has checked', async ($, on) => {
  mock.clock(on)
  mock.store(on, {})
  const rows: ReturnType<typeof row>[] = []
  on('session.messages', () => ({ value: rows }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('prompt.submit', ($, e) => ({ text: e.text }))
  on('classic.Stop', () => ({}))
  on('ui.log', () => ({ value: undefined }))

  await $.command.run({ command: 'work-map', args: 'finish on' })
  await $.prompt.submit({ text: 'Fix the cart', origin: { kind: 'composer' as const }, wait: false })
  await $.turn.start({ text: 'Fix the cart', turnId: 't' })
  rows.push(row('1', 'Edit', { file_path: '/w/cart.py' }))
  expect((await $.classic.Stop({ stop_hook_active: false })).block).toMatch(/cart\.py/)
  expect((await $.classic.Stop({ stop_hook_active: true })).block).toBeUndefined()
})
