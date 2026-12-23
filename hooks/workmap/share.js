// A picture of a session to post. It holds counts, times and fixed words only:
// never a file name, a command, a skill or a prompt.

import { duration } from './draw.js'
import { WIDTH as MAP_WIDTH, picture, text } from './picture.js'
import { REPOSITORY } from './replay-gif.js'

const WIDTH = 1200
const HEIGHT = 675

const CHANGES = [
  ['edit', 'edit', 'edits'], ['checks', 'check run', 'checks run'], ['agents', 'agent', 'agents'],
  ['read', 'read', 'reads'], ['shell', 'command', 'commands'], ['web', 'web lookup', 'web lookups'],
]

/** The picture as one SVG, 1200 by 675, which X and LinkedIn show uncropped. */
export function sharePicture(map, now) {
  const worked = map.worked + (map.thinkingSince === null ? 0 : now - map.thinkingSince)
  const messages = map.cells.think.count
  const steps = Object.entries(map.cells).reduce((sum, [area, cell]) => sum + (area === 'think' ? 0 : cell.count), 0)
  // The session as a whole: nothing running, no badge about the last message.
  const cells = Object.fromEntries(Object.entries(map.cells).map(([area, cell]) => [area, { ...cell, running: 0, failed: 0 }]))
  const still = { ...map, cells, running: new Map(), thinkingSince: null, stuck: null, use: null, turn: { since: 0, until: worked } }
  const drawn = picture(still, worked, { isShort: true, title: 'Worked' })
  const inner = drawn.source.replace(/^<svg [^>]*>/, `<svg x="20" y="50" width="670" height="575" viewBox="0 0 ${MAP_WIDTH} ${drawn.height}">`)
  const left = { anchor: 'start' }
  let body = text(720, 130, 'What Claude did', { ...left, size: 40, weight: 700 })
  body += text(720, 168, `${messages} ${messages === 1 ? 'message' : 'messages'}, ${duration(worked)} of work`, { ...left, size: 22, fill: '#c8a8ff' })
  body += text(720, 278, steps, { ...left, size: 96, fill: '#ffc21a', weight: 800 })
  body += text(720, 314, steps === 1 ? 'step' : 'steps', { ...left, size: 24, fill: '#c8a8ff' })
  CHANGES.filter(([area]) => map.cells[area].count > 0).forEach(([area, one, many], i) => {
    const count = map.cells[area].count
    const [x, y] = [720 + (i % 2) * 220, 384 + Math.floor(i / 2) * 62]
    body += text(x, y, count, { ...left, size: 32, weight: 700 })
    body += text(x, y + 24, count === 1 ? one : many, { ...left, size: 17, fill: '#c8a8ff' })
  })
  body += text(720, 600, 'Made with Youcisla Swarm', { ...left, size: 20, weight: 600 })
  body += text(720, 626, REPOSITORY, { ...left, size: 17, fill: '#ffc21a' })
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${HEIGHT}" viewBox="0 0 ${WIDTH} ${HEIGHT}"` +
    ` font-family="system-ui, sans-serif"><rect width="${WIDTH}" height="${HEIGHT}" fill="#21102e"/>${inner}${body}</svg>`
  )
}

/** A page that shows the picture and saves it as a PNG. It loads nothing and sends nothing. */
export function sharePage(map, now) {
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Work map picture</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<style>
body { background: #150a1e; color: #fff6ea; font: 16px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; text-align: center; }
svg { border-radius: 16px; height: auto; max-width: 100%; }
button { background: #ffc21a; border: 0; border-radius: 10px; color: #2b1237; cursor: pointer; font: 700 1rem system-ui, sans-serif; margin: 1rem; padding: .8rem 1.4rem; }
</style></head><body>
${sharePicture(map, now)}
<p><button type="button">Save picture</button></p>
<p>Counts and times only. No file name, command or prompt is in it.</p>
<script>
document.querySelector('button').onclick = () => {
  const image = new Image()
  image.onload = () => {
    const canvas = Object.assign(document.createElement('canvas'), { width: ${WIDTH * 2}, height: ${HEIGHT * 2} })
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height)
    Object.assign(document.createElement('a'), { download: 'work-map.png', href: canvas.toDataURL('image/png') }).click()
  }
  image.src = 'data:image/svg+xml,' + encodeURIComponent(document.querySelector('svg').outerHTML)
}
</script>
</body></html>
`
}

export const shareName = (at) => `work-map-picture-${new Date(at).toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-')}.html`
