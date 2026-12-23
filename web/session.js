// Sample sessions for the work map demo. The steps are made up; what the map
// shows for them comes from the plugin's own code in /workmap (hooks/workmap).

import { lines } from "./workmap/draw.js";
import { classify, createMap } from "./workmap/state.js";

const bash = (command) => ({ tool: "Bash", command });
const read = (file_path) => ({ tool: "Read", file_path });
const edit = (file_path) => ({ tool: "Edit", file_path });
const skill = (name) => ({ tool: "Skill", skill: name });
const agent = (label) => ({ tool: "Agent", label });

// Each step: seconds from the start, seconds it takes, the call, and what came of it.
// `repeats` is how many times in a row the same call had the same result.
export const SESSIONS = [
  {
    id: "bug",
    name: "Fix a bug",
    prompt: "The discount is missing from the cart total. Fix it.",
    steps: [
      { at: 1.2, takes: 0.9, call: skill("verify-first"), note: "Reproduce it before changing anything" },
      { at: 2.7, takes: 0.9, call: read("app/cart/cart.py") },
      { at: 3.8, takes: 0.9, call: read("app/cart/discounts.py") },
      { at: 4.9, takes: 0.8, call: read("tests/test_cart.py") },
      { at: 6.8, takes: 1.3, call: edit("tests/test_cart.py"), note: "A test that expects the discount" },
      { at: 8.7, takes: 2.2, call: bash("pytest -q"), isBad: true, note: "1 failed. The bug is reproduced" },
      { at: 12.3, takes: 1.4, call: edit("app/cart/cart.py"), note: "Apply the discount in Cart.total" },
      { at: 14.3, takes: 2.4, call: bash("pytest -q"), note: "14 passed" },
      { at: 17.2, takes: 1.3, call: bash("ruff check ."), note: "No problems" },
    ],
    ends: 19.6,
    reply: "Fixed. Cart.total skipped the discount. The new test failed before the change and passes now.",
    context: 21,
  },
  {
    id: "agents",
    name: "Research with agents",
    prompt: "Compare existing date libraries before we build our own.",
    steps: [
      { at: 1.1, takes: 0.9, call: skill("read-before-build"), note: "See what exists before writing code" },
      { at: 2.4, takes: 0.7, call: { tool: "TodoWrite" }, note: "Three questions, one agent each" },
      { at: 4, takes: 9.4, call: agent("size and speed"), by: 1 },
      { at: 4.3, takes: 9.9, call: agent("time zones"), by: 2 },
      { at: 4.6, takes: 8.2, call: agent("open issues"), by: 3 },
      { at: 5.4, takes: 2.6, call: { tool: "WebSearch" }, by: 1 },
      { at: 5.9, takes: 3, call: { tool: "WebFetch", url: "https://docs.example.com/zones" }, by: 2 },
      { at: 6.3, takes: 2.4, call: { tool: "mcp__github__list_issues" }, by: 3 },
      { at: 8.7, takes: 2.2, call: bash("node bench.js"), by: 1 },
      { at: 9.6, takes: 2, call: read("src/dates.ts"), by: 2 },
      { at: 9.4, takes: 2.2, call: { tool: "mcp__github__get_issue" }, by: 3 },
      { at: 15.6, takes: 1.6, call: edit("docs/dates.md"), note: "Write the comparison down" },
    ],
    ends: 18.6,
    reply: "No need to build one. My pick and the reasons, with sources, are in docs/dates.md.",
    context: 38,
  },
  {
    id: "safety",
    name: "Refuse a command",
    prompt: "Clean up the old build files.",
    steps: [
      { at: 1.1, takes: 1, call: bash("ls -la"), note: "Look before deleting" },
      { at: 2.9, takes: 1.2, call: bash("git status"), note: "2 files are not committed" },
      { at: 5, takes: 0, mark: ["safety", "waited for your approval"] },
      { at: 5, takes: 3.4, call: bash("rm -rf ."), isBad: true, note: "You refused it" },
      { at: 10, takes: 1.1, call: read(".gitignore") },
      { at: 12, takes: 1.4, call: bash("git clean -ndX"), note: "Dry run: 31 ignored files" },
      { at: 14.2, takes: 0, mark: ["safety", "waited for your approval"] },
      { at: 14.2, takes: 2.6, call: bash("git clean -fdX"), note: "You approved it" },
      { at: 17.6, takes: 1.2, call: bash("git status"), note: "Your 2 files are still there" },
    ],
    ends: 20,
    reply: "Removed 31 ignored build files. Your two uncommitted files are untouched.",
    context: 12,
  },
  {
    id: "loop",
    name: "Notice a loop",
    prompt: "Make the build pass.",
    steps: [
      { at: 1.1, takes: 1.8, call: bash("npm run build"), isBad: true, note: "Cannot find module ./theme" },
      { at: 4, takes: 1.8, call: bash("npm run build"), isBad: true, note: "Cannot find module ./theme" },
      { at: 6.9, takes: 1.8, call: bash("npm run build"), isBad: true, repeats: 3, note: "The map warns you: the same step failed 3 times" },
      { at: 12.2, takes: 1, call: { tool: "Grep", pattern: "theme" }, note: "The file is now src/theme.ts" },
      { at: 14.2, takes: 1.2, call: edit("src/app.ts"), note: "Correct the import" },
      { at: 16.2, takes: 1.8, call: bash("npm run build"), repeats: 0, note: "Built" },
    ],
    said: { at: 10.4, text: "You are repeating yourself. Find that file first." },
    ends: 18.8,
    reply: "The build passes. The import still used the old place of the theme file.",
    context: 17,
  },
];

/** Where a step belongs and its name, decided by the plugin. */
export function place(step) {
  if (step.mark) return { area: step.mark[0], label: step.mark[1] };
  if (step.call.tool === "Agent") return { area: "agents", label: step.call.label };
  return classify(step.call);
}

/** What the plugin knows `seconds` into a session. */
export function mapAt(session, seconds) {
  const moments = [];
  session.steps.forEach((step, i) => {
    moments.push([step.at, 1, i, step]);
    if (!step.mark) moments.push([step.at + step.takes, 0, i, step]);
  });
  moments.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
  const map = createMap();
  const ids = [];
  const isMain = (step) => !step.by || step.call.tool === "Agent";
  map.turnStarted(0);
  map.measured(1000 * session.context, null, 0, session.context);
  for (const [at, isStart, i, step] of moments) {
    if (at > seconds) break;
    const where = place(step);
    if (step.mark) map.mark(where.area, where.label, true, at * 1000);
    else if (isStart) {
      ids[i] = map.begin(where, at * 1000, isMain(step));
      if (where.area === "skills") map.skillLoaded(where.label, at * 1000);
    } else {
      map.end(ids[i], !step.isBad, at * 1000);
      // The plugin's reader of the conversation counts these.
      if (step.repeats !== undefined) map.repeated(where.area, where.label, step.repeats, step.isBad === true, at * 1000);
    }
  }
  if (seconds >= session.ends) map.turnEnded(session.ends * 1000);
  return map.get();
}

/** The first line the plugin writes under its map at that moment. */
export function lineAt(session, seconds) {
  return lines(mapAt(session, seconds), seconds * 1000)[0][0];
}
