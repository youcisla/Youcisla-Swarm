// The work map for Codex, Cursor and Gemini CLI, run the way those tools run it:
// one process for each hook message. node --test tests/workmap-cli.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { TOOLS } from '../hooks/workmap/adapters.js'

const CLI = fileURLToPath(new URL('../hooks/workmap/cli.js', import.meta.url))
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'workmap-'))
after(() => fs.rmSync(root, { recursive: true, force: true }))

function app(name) {
  const dir = path.join(root, name)
  const run = (args, input = '') => spawnSync(process.execPath, [CLI, ...args],
    { input, encoding: 'utf8', cwd: root, env: { ...process.env, YOUCISLA_SWARM_MAP_DIR: dir } })
  return {
    dir,
    run: (...args) => run(args).stdout,
    status: (...args) => run(args).status,
    hook: (tool, message) => {
      const { stdout, stderr, status } = run(['hook', tool], typeof message === 'string' ? message : JSON.stringify(message))
      assert.deepEqual([stdout, stderr, status], ['{}\n', '', 0], 'a hook never answers, complains or fails')
    },
    disk: () => fs.readdirSync(dir).map((file) => fs.readFileSync(path.join(dir, file), 'utf8')).join(''),
  }
}

const SECRET = 'ghp_Sentinel0123456789abcdef'

test('a Codex session is drawn from its hooks', () => {
  const map = app('codex')
  const say = (hook_event_name, more) => map.hook('codex', { session_id: 's1', cwd: '/w', hook_event_name, ...more })
  const call = (tool_use_id, tool_name, tool_input, tool_response) => {
    say('PreToolUse', { tool_use_id, tool_name, tool_input })
    if (tool_response !== undefined) say('PostToolUse', { tool_use_id, tool_name, tool_input, tool_response })
  }
  say('UserPromptSubmit', { prompt: `private ${SECRET}` })
  call('1', 'Bash', { command: `TOKEN=${SECRET} pytest -q` }, 'private output')
  call('2', 'apply_patch', { command: '*** Begin Patch\n*** Update File: src/cart.py\n@@\n-a\n+b' }, 'ok')
  call('3', 'Bash', { command: 'cat /s/verify-first/SKILL.md' }, '---\nname: verify-first\n---')
  call('4', 'mcp__github__list_issues', {}, { isError: true })
  call('5', 'update_plan', { plan: [{ step: 'private', status: 'completed' }, { step: 'x', status: 'pending' }] }, 'ok')
  say('PermissionRequest', { tool_name: 'Bash', tool_input: { command: 'git push', description: 'private' } })
  say('SubagentStart', { agent_id: 'a', agent_type: 'reviewer' })
  call('6', 'Bash', { command: 'sleep 9' })
  const live = map.run('show')
  assert.match(live, /^Codex work map/)
  assert.match(live, /▸ Agents +reviewer/)
  assert.match(live, /▸ Shell +sleep/)
  assert.match(live, /1 edit since the last passing check/, 'a check with an unknown result proves nothing')
  assert.match(live, /Task list: 1 of 2 done/)
  assert.match(live, /Skills: verify-first|✓ Skills +verify-first/)
  assert.doesNotMatch(live, /not seen loading/)
  assert.match(live, /✓ Safety +approval asked: git/)
  assert.match(live, /✗ Apps +github: list_issues/)
  assert.match(live, /Not reported by Codex: the result of shell commands/)
  say('SubagentStop', { agent_id: 'a', agent_type: 'reviewer' })
  say('Stop', { last_assistant_message: 'private' })
  const ended = map.run('show')
  assert.doesNotMatch(ended, /▸/, 'nothing runs after the turn')
  assert.match(ended, /• Shell +sleep/)
  assert.doesNotMatch(map.disk() + ended, /private|entinel|TOKEN|\/w\b/)
})

test('a Gemini CLI session tells failures from successes', () => {
  const map = app('gemini')
  const say = (hook_event_name, more) => map.hook('gemini', { session_id: 's1', hook_event_name, ...more })
  const call = (tool_name, tool_input, tool_response, more) => {
    say('BeforeTool', { tool_name, tool_input, ...more })
    say('AfterTool', { tool_name, tool_input, tool_response, ...more })
  }
  say('BeforeAgent', { prompt: 'private' })
  call('replace', { file_path: '/w/a.py' }, { llmContent: 'ok' })
  call('run_shell_command', { command: 'npm test' }, { llmContent: 'Output: x\nExit Code: 1' })
  assert.match(map.run('show'), /✗ Checks +npm test[^]*✓ Edit +a\.py/)
  assert.match(map.run('show'), /1 edit since/)
  call('run_shell_command', { command: 'npm test' }, { llmContent: 'Output: Exit Code: 0 is good' })
  assert.doesNotMatch(map.run('show'), /1 edit since/)
  call('activate_skill', { name: 'verify-first' }, { error: { message: 'private' } })
  assert.match(map.run('show'), /verify-first: skill text not seen loading \(the call failed or was refused\)/)
  call('mcp_youcisla-swarm_get_skill', { skill_id: 'plan-first' }, { llmContent: 'x' },
    { mcp_context: { server_name: 'youcisla-swarm', tool_name: 'get_skill' } })
  assert.match(map.run('show'), /✓ Skills +plan-first/)
  assert.doesNotMatch(map.disk(), /private/)
})

test('a Cursor session is drawn from finished steps only', () => {
  const map = app('cursor')
  const say = (hook_event_name, more) => map.hook('cursor', { conversation_id: 'c1', user_email: 'me@example.com', hook_event_name, ...more })
  say('postToolUse', { tool_use_id: '1', tool_name: 'Shell', tool_input: { command: 'pytest' }, tool_output: '{"exitCode":1}', duration: 5000 })
  say('postToolUseFailure', { tool_use_id: '2', tool_name: 'Shell', tool_input: { command: 'rm -rf x' }, failure_type: 'permission_denied', duration: 1 })
  say('postToolUse', { tool_use_id: '3', tool_name: 'Read', tool_input: { path: '/w/b.py' }, tool_output: 'private', duration: 2 })
  say('subagentStop', { subagent_type: 'explore', status: 'completed', duration_ms: 90_000, summary: 'private' })
  const view = map.run('show')
  assert.match(view, /✓ Agents +explore[ ▬]+1m 30s/)
  assert.match(view, /✗ Safety +refused: rm/)
  assert.match(view, /✗ Checks +pytest[ ▬]+5s/)
  assert.doesNotMatch(map.disk(), /private|example\.com/)
  const config = TOOLS.cursor.config('x')
  for (const name of Object.keys(config.hooks)) assert.match(name, /^post|top$/i, 'nothing that could take part in a permission')
})

test('odd messages are ignored', () => {
  const map = app('odd')
  for (const tool of [...Object.keys(TOOLS), 'other']) {
    for (const message of ['', 'not json', 'null', '[]', '{}', '{"session_id":"s"}',
      '{"session_id":"s","conversation_id":"s","hook_event_name":"PreToolUse"}',
      '{"session_id":"s","conversation_id":"s","hook_event_name":"postToolUse","tool_name":7}']) map.hook(tool, message)
  }
  assert.equal(map.status('show', '99'), 1)
  assert.equal(map.status('nonsense'), 1)
})

test('sessions are listed, compared, exported, limited and deleted', () => {
  const map = app('many')
  const step = (session, file) => {
    const e = { session_id: session, tool_use_id: file, tool_name: 'view_image', tool_input: { path: file } }
    map.hook('codex', { ...e, hook_event_name: 'PreToolUse' })
    map.hook('codex', { ...e, hook_event_name: 'PostToolUse', tool_response: 'ok' })
  }
  for (let i = 0; i < 12; i++) step(`s${i}`, `f${i}.png`)
  fs.writeFileSync(path.join(map.dir, 'keep.txt'), 'mine')
  assert.equal(map.run('list').trim().split('\n').length, 10)
  assert.match(map.run('compare', '2', '1'), /first difference is step 1/)
  const file = /^Saved (.+)$/m.exec(map.run('export', '1'))[1]
  assert.match(fs.readFileSync(file, 'utf8'), /<svg[^]*\.png/)
  assert.equal(map.status('delete'), 1)
  assert.equal(map.run('delete', '1'), 'Deleted 1 session.\n')
  assert.equal(map.run('delete', 'all'), 'Deleted 9 sessions.\n')
  assert.deepEqual(fs.readdirSync(map.dir), ['keep.txt'])
  if (process.platform !== 'win32') assert.equal(fs.statSync(map.dir).mode & 0o777, 0o700)
})

test('setup prints settings a tool can read and changes no file', () => {
  const map = app('setup')
  for (const tool of Object.keys(TOOLS)) {
    const text = map.run('setup', tool)
    const config = JSON.parse(text.slice(text.indexOf('\n{'), text.lastIndexOf('\n}') + 2))
    assert.ok(JSON.stringify(config).includes(`hook ${tool}`))
  }
  assert.equal(fs.existsSync(map.dir), false)
})

test('a session can be recapped, drawn by agent and saved as a GIF page', () => {
  const map = app('more')
  const send = (hook_event_name, rest = {}) => map.hook('codex', { session_id: 's', hook_event_name, ...rest })
  assert.equal(map.status('recap'), 1, 'nothing recorded yet')
  send('UserPromptSubmit')
  send('SubagentStart', { agent_id: 'a', agent_type: 'reviewer' })
  send('SubagentStop', { agent_id: 'a', agent_type: 'reviewer' })
  send('Stop')
  assert.match(map.run('recap', '1'), /1 agent/)
  assert.match(map.run('recap', '1', '--markdown'), /^## Session recap/)
  assert.match(map.run('agents', '1'), /1\. reviewer/)
  const file = /^Saved (.+)$/m.exec(map.run('gif', '1'))[1]
  assert.match(fs.readFileSync(file, 'utf8'), /Save GIF/)
})

test('the made-up session needs no recording', () => {
  const map = app('demo')
  assert.match(map.run('demo'), /Sample work map[^]*made up/)
  assert.match(map.run('recap', 'demo'), /README\.md/)
  assert.match(map.run('agents', 'demo'), /Handed back/)
  assert.equal(map.status('delete', 'demo'), 0)
  assert.equal(fs.existsSync(map.dir), false, 'it leaves nothing behind')
})

test('a drawing fits the terminal, whatever its size and colors', () => {
  const draw = (columns, rows, depth) => {
    const terminal = `Object.assign(process.stdout, { isTTY: true, columns: ${columns}, rows: ${rows}, getColorDepth: () => ${depth} })`
    const { NO_COLOR, ...env } = process.env
    return spawnSync(process.execPath, ['--import', `data:text/javascript,${encodeURIComponent(terminal)}`, CLI, 'show', 'demo'], { encoding: 'utf8', env }).stdout
  }
  for (const [columns, rows, depth] of [[150, 44, 24], [80, 24, 24], [60, 20, 8], [40, 12, 4]]) {
    const text = draw(columns, rows, depth)
    const lines = text.trimEnd().replace(/\x1b\[[\d;]*m/g, '').split('\n')
    assert.ok(lines.length < rows, `${lines.length} lines in ${rows} rows`)
    for (const line of lines) assert.ok(line.length <= columns, `${line.length} of ${columns} columns: ${line}`)
    assert.match(lines.join('\n'), /Sample work map/)
    // Codes that a terminal with fewer colors would print as text or draw wrong.
    if (depth < 24) assert.doesNotMatch(text, /[34]8;2;/)
    if (depth < 8) assert.doesNotMatch(text, /[34]8;/)
  }
})
