// Draws the plugin's work map for made-up activity, with the plugin's own code.
// The website shows it. After a change to hooks/workmap, run
//   node scripts/gen-work-map-demo.mjs
// and rebuild the site. tests/test_site_home.py compares the two.
import { writeFileSync } from 'node:fs'
import { describe, history, honeycomb, lines } from '../hooks/workmap/draw.js'
import { createMap } from '../hooks/workmap/state.js'

const map = createMap()
let now = 0
const run = (area, label, seconds, isOk = true) => {
  const id = map.begin({ area, label }, now)
  now += seconds * 1000
  map.end(id, isOk, now)
}

map.turnStarted(now)
run('plan', 'TodoWrite', 1)
run('skills', 'read-before-build', 1)
for (const file of ['cart.py', 'models.py', 'test_cart.py', 'prices.py', 'README.md']) run('read', file, 1)
run('shell', 'List recent commits', 1)
map.turnEnded()
map.turnStarted(now)
run('skills', 'verify-first', 1)
run('edit', 'test_cart.py', 2)
run('checks', 'pytest', 6, false)
run('edit', 'cart.py', 2)
run('edit', 'prices.py', 2)
map.begin({ area: 'checks', label: 'pytest' }, now)
now += 4000

const state = map.get()
const demo = {
  alt: describe(state),
  svg: honeycomb(state),
  lines: [...lines(state, now), [`Skills: ${state.skills.join(', ')}`, 'dim'], ...history(state)],
}
const text = JSON.stringify(demo, null, 2) + '\n'
if (process.argv.includes('--print')) process.stdout.write(text)
else writeFileSync(new URL('../data/work-map-demo.json', import.meta.url), text)
