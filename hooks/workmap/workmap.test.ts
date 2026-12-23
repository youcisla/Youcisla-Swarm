// Runs the work map inside Claude Code's own test kit: claude plugin test
import { expect, mock, test } from 'claude-code/testing'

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

test('the pane follows tool calls in every app', async ($, on) => {
  mock.clock(on)
  on('tool.call', ($, e) => (e.tool === 'Bash' ? { deny: 'no' } : { result: 'ok' }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))

  await $.turn.start({ text: 'hi', turnId: 't' })
  await $.tool.call({ tool: 'Edit', file_path: '/w/cart.py', old_string: 'a', new_string: 'b' })
  await $.tool.call({ tool: 'Bash', command: 'ls', description: 'List files' })

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: /✓ Edit: cart\.py/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /✗ Shell: List files/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: '1 edit since the last passing check' })).toBeDefined()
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
  expect(saved.get('isOpen')).toBe(true)
  await $.command.run({ command: 'work-map', args: '' })
  expect(saved.get('isOpen')).toBe(false)
  expect(calls).toEqual(['open work-map', 'close work-map'])
})

test('the session start registers the command', async ($, on) => {
  mock.clock(on)
  mock.store(on, {})
  const names: string[] = []
  on('session.start', () => ({ cwd: '/w' }))
  on('command.register', ($, e) => {
    names.push(e.name)
    return { value: undefined }
  })
  await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/w' })
  expect(names).toEqual(['work-map'])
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
  on('tool.call', () => ({ result: 'ok' }))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  const run = (args: string) => $.command.run({ command: 'work-map', args })
  const count = () => [...saved.keys()].filter((key) => key.startsWith('recording:')).length

  await run('record on')
  await $.turn.start({ text: 'hi', turnId: 't' })
  await $.tool.call({ tool: 'Read', file_path: '/w/cart.py' })
  await $.turn.complete({ turnId: 't', reason: 'answer', answer: '', durationMs: 1, isAborted: false })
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

test('permission decisions, hooks and context use reach the pane', async ($, on) => {
  mock.clock(on)
  on('tool.check', () => ({ decision: 'deny', reason: 'no', rule: 'Bash(git push:*)' }))
  on('prompt.attachment', ($, e) => ({ text: e.text }))
  on('session.measure', ($, e) => ({ changed: e.changed }))

  const verdict = await $.tool.check({ tool: 'Bash', input: { command: 'git push' }, tool_use_id: 'a' })
  expect(verdict.decision).toBe('deny')
  await $.prompt.attachment({ type: 'hook_context', text: 'x', origin: { kind: 'hook', event: 'Stop' } })
  for (const tokens of [1000, 6000]) {
    await $.session.measure({ context: { tokens, window: 200000 }, rateLimits: [], changed: ['context'] })
  }

  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /✗ Safety: refused by a rule: git/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Hooks: Stop/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /5\.0k more tokens in context/ })).toBeDefined()
  await ui.unmount()
})
