// A session as a GIF that plays forever, for a post or a slide. Like the picture
// to share, it holds counts, times and fixed words only: never a file name, a
// command, a skill or a prompt.
//
// The map can write text files but cannot draw pixels, so it saves a web page
// that holds the drawings and turns them into a GIF in the browser.

import { duration } from './draw.js'
import { picture, text } from './picture.js'
import { replay } from './recording.js'

const WIDTH = 960
const HEIGHT = 540
const FRAMES = 48
const FRAME_MS = 160
const LAST_MS = 2600

export const REPOSITORY = 'github.com/youcisla/youcisla-swarm'

const COUNTS = [
  ['read', 'read', 'reads'], ['edit', 'edit', 'edits'], ['checks', 'check run', 'checks run'],
  ['agents', 'agent', 'agents'], ['shell', 'command', 'commands'], ['web', 'web lookup', 'web lookups'],
]

/** One moment of the session as an SVG. */
function frame(recording, count, share) {
  const { map, now } = replay(recording, count)
  const drawn = picture({ ...map, use: null }, now, { isShort: true })
  // Smaller only if the map ever grows past the room on the left.
  const scale = Math.min(1, 580 / drawn.width, (HEIGHT - 16) / drawn.height)
  const [wide, high] = [drawn.width * scale, drawn.height * scale].map(Math.round)
  const inner = drawn.source.replace(/^<svg [^>]*>/, `<svg x="10" y="${Math.round((HEIGHT - 5 - high) / 2)}" width="${wide}" height="${high}" viewBox="0 0 ${drawn.width} ${drawn.height}">`)
  const steps = Object.entries(map.cells).reduce((sum, [area, cell]) => sum + (area === 'think' ? 0 : cell.count), 0)
  const messages = map.cells.think.count
  const worked = map.worked + (map.thinkingSince === null ? 0 : now - map.thinkingSince)
  const left = { anchor: 'start' }
  let body = text(624, 84, 'What the AI did', { ...left, size: 30, weight: 700 })
  body += text(624, 114, `${messages} ${messages === 1 ? 'message' : 'messages'}, ${duration(worked)} of work`, { ...left, size: 17, fill: '#c8a8ff' })
  body += text(624, 200, steps, { ...left, size: 74, fill: '#ffc21a', weight: 800 })
  body += text(624, 228, steps === 1 ? 'step' : 'steps', { ...left, size: 18, fill: '#c8a8ff' })
  // Every kind keeps its place from the first frame on, so that nothing jumps.
  COUNTS.forEach(([area, one, many], i) => {
    const value = map.cells[area].count
    const [x, y] = [624 + (i % 2) * 160, 286 + Math.floor(i / 2) * 56]
    body += text(x, y, value, { ...left, size: 26, weight: 700, fill: value === 0 ? '#75588a' : '#fff6ea' })
    body += text(x, y + 20, value === 1 ? one : many, { ...left, size: 14, fill: '#c8a8ff' })
  })
  body += `<rect y="${HEIGHT - 5}" width="${WIDTH}" height="5" fill="#38204a"/><rect y="${HEIGHT - 5}" width="${Math.round(WIDTH * share)}" height="5" fill="#ffc21a"/>`
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${HEIGHT}" viewBox="0 0 ${WIDTH} ${HEIGHT}"` +
    ` font-family="system-ui, sans-serif"><rect width="${WIDTH}" height="${HEIGHT}" fill="#21102e"/>${inner}${body}</svg>`
  )
}

/** Up to 48 moments, spread evenly over what happened, so that waiting takes no time. */
export function frames(recording) {
  const last = recording.events.length
  const count = Math.min(FRAMES, last)
  const shown = Array.from({ length: count }, (_, i) => frame(recording, Math.ceil((last * (i + 1)) / count), (i + 1) / count))
  // Two events at one moment can look the same.
  return shown.filter((source, i) => source !== shown[i - 1])
}

/** Who made it and where to get it. The page can leave it out. */
export const signature = () =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${HEIGHT}" viewBox="0 0 ${WIDTH} ${HEIGHT}" font-family="system-ui, sans-serif">` +
  text(624, 484, 'Made with Youcisla Swarm', { anchor: 'start', size: 17, weight: 700 }) +
  text(624, 506, REPOSITORY, { anchor: 'start', size: 15, fill: '#ffc21a' }) +
  '</svg>'

// The GIF writer, as text because it runs in the page. `images` are RGBA pixels
// of one size and `waits` the hundredths of a second that each one stays.
export const ENCODER = String.raw`
function encodeGif(images, width, height, waits) {
  const out = []
  const word = (value) => out.push(value & 255, value >> 8)
  const size = width * height
  // One palette for all images: the 255 most used colors. The last place means "unchanged".
  const found = new Map()
  for (const data of images) {
    for (let i = 0; i < size * 4; i += 4) {
      const key = ((data[i] >> 3) << 10) | ((data[i + 1] >> 3) << 5) | (data[i + 2] >> 3)
      const color = found.get(key)
      if (color) color.n++
      else found.set(key, { key, n: 1, rgb: [data[i], data[i + 1], data[i + 2]] })
    }
  }
  const palette = [...found.values()].sort((a, b) => b.n - a.n).slice(0, 255).map((color) => color.rgb)
  const place = new Uint8Array(32768)
  for (const { key, rgb } of found.values()) {
    let best = Infinity
    palette.forEach((other, i) => {
      const far = (rgb[0] - other[0]) ** 2 + (rgb[1] - other[1]) ** 2 + (rgb[2] - other[2]) ** 2
      if (far < best) [best, place[key]] = [far, i]
    })
  }
  out.push(...[...'GIF89a'].map((c) => c.charCodeAt(0)))
  word(width)
  word(height)
  out.push(0xf7, 0, 0)
  for (let i = 0; i < 256; i++) out.push(...(palette[i] ?? [0, 0, 0]))
  // Play forever.
  out.push(0x21, 0xff, 11, ...[...'NETSCAPE2.0'].map((c) => c.charCodeAt(0)), 3, 1, 0, 0, 0)
  const before = new Int16Array(size).fill(-1)
  images.forEach((data, index) => {
    const pixels = new Uint8Array(size)
    let [left, top, right, bottom] = [width, height, -1, -1]
    for (let p = 0, i = 0; p < size; p++, i += 4) {
      const color = place[((data[i] >> 3) << 10) | ((data[i + 1] >> 3) << 5) | (data[i + 2] >> 3)]
      if (before[p] === color) {
        pixels[p] = 255
        continue
      }
      before[p] = pixels[p] = color
      const [x, y] = [p % width, (p / width) | 0]
      if (x < left) left = x
      if (x > right) right = x
      if (y < top) top = y
      if (y > bottom) bottom = y
    }
    if (right < 0) [left, top, right, bottom] = [0, 0, 0, 0]
    out.push(0x21, 0xf9, 4, 0x05)
    word(waits[index])
    out.push(255, 0, 0x2c)
    word(left)
    word(top)
    word(right - left + 1)
    word(bottom - top + 1)
    out.push(0, 8)
    // LZW, in blocks of at most 255 bytes.
    let block = []
    let bits = 0
    let held = 0
    let wide = 9
    let next = 258
    let codes = new Map()
    const flush = () => {
      if (block.length > 0) out.push(block.length, ...block)
      block = []
    }
    const write = (code) => {
      bits |= code << held
      held += wide
      while (held >= 8) {
        block.push(bits & 255)
        if (block.length === 255) flush()
        bits >>= 8
        held -= 8
      }
    }
    write(256)
    let prefix = -1
    for (let y = top; y <= bottom; y++) {
      for (let x = left; x <= right; x++) {
        const color = pixels[y * width + x]
        if (prefix < 0) {
          prefix = color
          continue
        }
        const key = (prefix << 8) | color
        const code = codes.get(key)
        if (code !== undefined) {
          prefix = code
          continue
        }
        write(prefix)
        if (next < 4096) {
          if (next === 1 << wide) wide++
          codes.set(key, next++)
        } else {
          write(256)
          codes = new Map()
          next = 258
          wide = 9
        }
        prefix = color
      }
    }
    write(prefix)
    // The reader adds one more code after this one, which can widen the last.
    if (next === 1 << wide && wide < 12) wide++
    write(257)
    if (held > 0) block.push(bits & 255)
    flush()
    out.push(0)
  })
  out.push(0x3b)
  return Uint8Array.from(out)
}
`

const PAGE = String.raw`
const { shown, mark, width, height, waits } = JSON.parse(document.querySelector('#frames').textContent)
const [screen, save, play, signed, state] = ['canvas', '#save', '#play', '#signed', '#state'].map((name) => document.querySelector(name))
const pen = screen.getContext('2d', { willReadFrequently: true })
const load = (source) => new Promise((done, failed) => {
  const image = new Image()
  image.onload = () => done(image)
  image.onerror = failed
  image.src = 'data:image/svg+xml,' + encodeURIComponent(source)
})
let images, stamp, at = 0, timer
const draw = (i) => {
  pen.drawImage(images[i], 0, 0)
  if (signed.checked) pen.drawImage(stamp, 0, 0)
}
const step = () => {
  draw(at)
  timer = setTimeout(step, waits[at] * 10)
  at = (at + 1) % images.length
}
const toggle = () => {
  if (timer) timer = clearTimeout(timer)
  else step()
  play.textContent = timer ? 'Pause' : 'Play'
}
play.onclick = toggle
signed.onchange = () => draw((at + images.length - 1) % images.length)
save.onclick = () => {
  save.disabled = true
  state.textContent = 'Making the GIF…'
  // Later, so that the line above is seen first.
  setTimeout(() => {
    const pixels = images.map((_, i) => {
      draw(i)
      return pen.getImageData(0, 0, width, height).data
    })
    const file = new Blob([encodeGif(pixels, width, height, waits)], { type: 'image/gif' })
    const link = Object.assign(document.createElement('a'), { download: 'work-map.gif', href: URL.createObjectURL(file) })
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 60000)
    save.disabled = false
    state.textContent = 'Saved work-map.gif, ' + Math.max(1, Math.round(file.size / 1024)) + ' KB. It plays forever.'
  }, 50)
}
Promise.all([...shown, mark].map(load)).then((all) => {
  stamp = all.pop()
  images = all
  at = images.length - 1
  draw(at)
  save.disabled = play.disabled = false
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    at = 0
    toggle()
  }
})
`

/** A page that plays the session and saves it as a GIF. It loads nothing and sends nothing. */
export function gifPage(recording) {
  const shown = frames(recording)
  const waits = shown.map((_, i) => (i === shown.length - 1 ? LAST_MS : FRAME_MS) / 10)
  const data = JSON.stringify({ shown, mark: signature(), width: WIDTH, height: HEIGHT, waits }).replaceAll('<', '\\u003c')
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Work map replay</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<style>
body { background: #150a1e; color: #fff6ea; font: 16px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; text-align: center; }
canvas { border-radius: 16px; height: auto; max-width: 100%; }
button { background: #ffc21a; border: 0; border-radius: 10px; color: #2b1237; cursor: pointer; font: 700 1rem system-ui, sans-serif; margin: 1rem .3rem; padding: .8rem 1.4rem; }
button:disabled { cursor: wait; opacity: .5; }
#play { background: #3b2150; color: #fff6ea; }
</style></head><body>
<canvas width="${WIDTH}" height="${HEIGHT}" role="img" aria-label="The work map of one session, played from start to end"></canvas>
<p><button id="save" type="button" disabled>Save GIF</button><button id="play" type="button" disabled>Play</button></p>
<p><label><input id="signed" type="checkbox" checked> Show “Made with Youcisla Swarm”</label></p>
<p id="state" role="status">Counts and times only. No file name, command or prompt is in it.</p>
<script type="application/json" id="frames">${data}</script>
<script>${ENCODER}${PAGE}</script>
</body></html>
`
}

export const gifName = (at) => `work-map-replay-${new Date(at).toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-')}.html`
