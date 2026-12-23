// Turns the hook messages of other coding tools into the work map's own events.
// Plain functions. Each one reads the documented fields and ignores the rest,
// so a prompt, an answer or a tool's output never gets past this file.
//
// An event is one of:
//   { kind: 'turn' } { kind: 'done' }
//   { kind: 'begin', id, call }           a tool call or an agent starts
//   { kind: 'end', id, call, isOk, ms }   isOk is null when the tool does not say
//   { kind: 'mark', area, label, isOk }   something that happened at once
//   { kind: 'steps', done, total }        the tool's own task list

import { createHash } from 'node:crypto'
import { classify, clean } from './state.js'

const short = (value) => createHash('sha256').update(JSON.stringify(value ?? null)).digest('hex').slice(0, 12)

/** One name for the argument that holds a file's path. */
const pathOf = (input) => input?.file_path ?? input?.path ?? input?.target_file ?? input?.notebook_path

const todos = (list) => ({
  kind: 'steps',
  done: list.filter((item) => item?.status === 'completed').length,
  total: list.length,
})

const agentCall = (type) => ({ area: 'agents', label: clean(type || 'agent') })

/** A skill is often loaded by printing its file in the shell. */
function shell(command) {
  const skill = /([^\s/\\'"]+)[\\/]SKILL\.md\b/.exec(String(command ?? ''))
  return skill ? { area: 'skills', label: clean(skill[1]), isFile: true } : classify({ tool: 'Bash', command })
}

// ----- Codex -----

function codexCall(tool, input) {
  if (tool === 'Bash') return shell(input?.command)
  if (tool === 'apply_patch') {
    const file = /^\*\*\* (?:Update|Add|Delete) File: (.+)$/m.exec(String(input?.command ?? ''))
    return classify({ tool: 'Edit', file_path: file?.[1].trim() ?? 'patch' })
  }
  if (tool === 'view_image') return classify({ tool: 'Read', file_path: pathOf(input) })
  return classify({ tool })
}

function codex(e) {
  const tool = String(e.tool_name ?? '')
  // An agent is followed by its own start and stop.
  if (tool === 'spawn_agent') return []
  switch (e.hook_event_name) {
    case 'UserPromptSubmit': return [{ kind: 'turn' }]
    case 'Stop':
    case 'Interrupt': return [{ kind: 'done' }]
    case 'PreToolUse': return [{ kind: 'begin', id: short(e.tool_use_id), call: codexCall(tool, e.tool_input) }]
    case 'PostToolUse': {
      const call = codexCall(tool, e.tool_input)
      // For a shell command Codex passes the output on without its exit code.
      // Only a skill's own heading proves that its text arrived.
      const isOk = tool !== 'Bash' ? e.tool_response?.isError !== true
        : call.isFile && /^name:/m.test(String(e.tool_response).slice(0, 2000)) ? true : null
      const events = [{ kind: 'end', id: short(e.tool_use_id), call, isOk }]
      if (tool === 'update_plan' && Array.isArray(e.tool_input?.plan)) events.push(todos(e.tool_input.plan))
      return events
    }
    case 'PermissionRequest': {
      const { label } = codexCall(tool, e.tool_input)
      return [{ kind: 'mark', area: 'safety', label: clean(`approval asked: ${label}`), isOk: true }]
    }
    case 'SubagentStart': return [{ kind: 'begin', id: short(e.agent_id), call: agentCall(e.agent_type) }]
    case 'SubagentStop': return [{ kind: 'end', id: short(e.agent_id), call: agentCall(e.agent_type), isOk: null }]
    default: return []
  }
}

// ----- Gemini CLI -----

const GEMINI = {
  read_file: 'Read', read_many_files: 'Glob', list_directory: 'LS', glob: 'Glob', grep_search: 'Grep',
  search_file_content: 'Grep', get_internal_docs: 'Read', replace: 'Edit', write_file: 'Write',
  google_web_search: 'WebSearch', web_fetch: 'WebFetch', activate_skill: 'Skill',
}

function geminiCall(e) {
  const { tool_name: tool, tool_input: input, mcp_context: mcp } = e
  if (mcp?.server_name) return classify({ tool: `mcp__${mcp.server_name}__${mcp.tool_name}`, skill_id: input?.skill_id })
  if (tool === 'run_shell_command') return shell(input?.command)
  if (tool === 'save_memory') return { area: 'memory', label: 'save_memory' }
  const call = classify({ tool: GEMINI[tool] ?? tool, file_path: pathOf(input), skill: input?.name })
  // This tool hands the skill's text over itself, or fails.
  return tool === 'activate_skill' ? { ...call, isFile: true } : call
}

function gemini(e) {
  // Gemini gives a call no id. The same call twice at once is counted right,
  // and only its time may be off.
  const id = short([e.tool_name, e.tool_input])
  switch (e.hook_event_name) {
    case 'BeforeAgent': return [{ kind: 'turn' }]
    case 'AfterAgent': return [{ kind: 'done' }]
    case 'BeforeTool': return [{ kind: 'begin', id, call: geminiCall(e) }]
    case 'AfterTool': {
      const response = e.tool_response
      const text = typeof response?.llmContent === 'string' ? response.llmContent : ''
      const isFailed = Boolean(response?.error) || (e.tool_name === 'run_shell_command' && /^(?:Exit Code|Signal): /m.test(text.slice(-200)))
      const events = [{ kind: 'end', id, call: geminiCall(e), isOk: !isFailed }]
      if (e.tool_name === 'write_todos' && Array.isArray(e.tool_input?.todos)) events.push(todos(e.tool_input.todos))
      return events
    }
    case 'Notification':
      return e.notification_type === 'ToolPermission'
        ? [{ kind: 'mark', area: 'safety', label: 'approval asked', isOk: true }]
        : []
    default: return []
  }
}

// ----- Cursor -----

const CURSOR = { Read: 'Read', Write: 'Write', Edit: 'Edit', StrReplace: 'Edit', Delete: 'Edit', Grep: 'Grep', Glob: 'Glob', LS: 'LS' }

function cursorCall(tool, input) {
  if (tool === 'Shell') return shell(input?.command)
  // An MCP tool arrives as "MCP:tool", without the server's name.
  if (tool.startsWith('MCP:')) return classify({ tool: `mcp__${tool.slice(4)}` })
  if (tool === 'WebSearch' || tool === 'WebFetch') return classify({ tool, url: input?.url })
  return classify({ tool: CURSOR[tool] ?? tool, file_path: pathOf(input) })
}

function exitCode(output) {
  try {
    return JSON.parse(output)?.exitCode ?? null
  } catch {
    return null
  }
}

// Only events that come after the fact are used. An answer to the ones before a
// call would take part in Cursor's decision to allow it.
function cursor(e) {
  const tool = String(e.tool_name ?? '')
  const isAgent = tool === 'Task'
  const ms = Number(e.duration) || 0
  switch (e.hook_event_name) {
    case 'stop': return [{ kind: 'done' }]
    case 'postToolUse': {
      if (isAgent) return []
      const code = tool === 'Shell' ? exitCode(e.tool_output) : 0
      const events = [{ kind: 'end', id: short(e.tool_use_id), call: cursorCall(tool, e.tool_input), isOk: code === null ? null : code === 0, ms }]
      if (tool === 'TodoWrite' && Array.isArray(e.tool_input?.todos)) events.push(todos(e.tool_input.todos))
      return events
    }
    case 'postToolUseFailure': {
      if (isAgent) return []
      const call = cursorCall(tool, e.tool_input)
      const events = [{ kind: 'end', id: short(e.tool_use_id), call, isOk: false, ms }]
      if (e.failure_type === 'permission_denied') {
        events.push({ kind: 'mark', area: 'safety', label: clean(`refused: ${call.label}`), isOk: false })
      }
      return events
    }
    case 'subagentStop':
      return [{ kind: 'end', id: short([e.agent_transcript_path, e.duration_ms]), call: agentCall(e.subagent_type), isOk: e.status === 'completed', ms: Number(e.duration_ms) || 0 }]
    default: return []
  }
}

// ----- What each tool offers -----

const matched = (names, command, more = {}) =>
  Object.fromEntries(names.map((name) => [name, [{ hooks: [{ type: 'command', command, ...more }] }]]))

export const TOOLS = {
  codex: {
    name: 'Codex',
    read: codex,
    session: (e) => e.session_id,
    file: '~/.codex/hooks.json',
    after: 'Codex asks you to review and trust the new hooks: type /hooks in Codex.',
    missing: ['the result of shell commands', 'web searches', 'hooks', 'memory', 'context and cost'],
    silent: ['web', 'hooks', 'memory'],
    config: (command) => ({
      hooks: matched(['UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'PermissionRequest', 'SubagentStart', 'SubagentStop', 'Stop'],
        command, { timeout: 5 }),
    }),
  },
  cursor: {
    name: 'Cursor',
    read: cursor,
    session: (e) => e.conversation_id,
    file: '~/.cursor/hooks.json',
    after: 'Cursor reads the file again by itself. If nothing appears, restart it.',
    missing: ['what is running right now (steps appear when they finish)', 'hooks', 'memory', 'context and cost'],
    silent: ['hooks', 'memory'],
    config: (command) => ({
      version: 1,
      hooks: Object.fromEntries(['postToolUse', 'postToolUseFailure', 'subagentStop', 'stop'].map((name) => [name, [{ command }]])),
    }),
  },
  gemini: {
    name: 'Gemini CLI',
    read: gemini,
    session: (e) => e.session_id,
    file: '~/.gemini/settings.json',
    after: 'Restart Gemini CLI to load the hooks.',
    missing: ['agents as a group', 'other hooks', 'context and cost'],
    silent: ['agents', 'hooks'],
    // Gemini counts the limit in milliseconds.
    config: (command) => ({
      hooks: matched(['BeforeAgent', 'BeforeTool', 'AfterTool', 'AfterAgent', 'Notification'], command, { timeout: 5000 }),
    }),
  },
}
