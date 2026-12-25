// Stores one drawing of the plugin's work map for a sample session, with the
// plugin's own code. The website shows it until its demo starts, and where
// scripts are off. After a change to hooks/workmap or web/session.js, run
//   python scripts/gen-site-data.py && node scripts/gen-work-map-demo.mjs
// and build the site again. tests/test_site_home.py compares the two.
import { writeFileSync } from 'node:fs'
import { SESSIONS, mapAt } from '../web/session.js'
import { describe, history, lines } from '../web/workmap/draw.js'
import { picture } from '../web/workmap/picture.js'

const seconds = 15.5
const map = mapAt(SESSIONS[0], seconds)
const { source, height } = picture(map, seconds * 1000)
const demo = {
  alt: describe(map),
  svg: source,
  height,
  lines: [...lines(map, seconds * 1000), ...history(map).slice(0, 4)].map(([text, tone]) => [text, tone]),
}
const text = JSON.stringify(demo, null, 2) + '\n'
if (process.argv.includes('--print')) process.stdout.write(text)
else writeFileSync(new URL('../data/work-map-demo.json', import.meta.url), text)
