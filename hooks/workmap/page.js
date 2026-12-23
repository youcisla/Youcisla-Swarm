// A recording as one web page: no scripts, no remote files.

import { NAMES, duration, lines } from './draw.js'
import { picture } from './picture.js'
import { replay, steps, summary } from './recording.js'

const escape = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.codePointAt(0)};`)

export function page(recording) {
  const title = escape(`Work map: ${summary(recording)}`)
  const { map, now } = replay(recording)
  const rows = steps(recording)
    .map((step) => {
      const cells = [duration(step.at), NAMES[step.area], step.label, step.outcome, step.ms === undefined ? '' : duration(step.ms)]
      return `<tr>${cells.map((cell) => `<td>${escape(cell)}</td>`).join('')}</tr>`
    })
    .join('\n')
  const notes = lines(map, now).map(([text]) => `<li>${escape(text)}</li>`).join('')
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>${title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>
:root { color-scheme: light dark; }
body { font: 16px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; }
svg { max-width: 100%; height: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { border-bottom: 1px solid #8886; padding: .4rem .6rem; text-align: left; overflow-wrap: anywhere; }
</style></head><body><h1>${title}</h1>
${picture(map, now).source}
<ul>${notes}</ul>
<table><thead><tr><th>After</th><th>Work</th><th>Name</th><th>Result</th><th>Took</th></tr></thead>
<tbody>
${rows}
</tbody></table>
<p>${recording.tool ? '' : 'Only the main conversation is listed. Steps inside agents are in the counts. '}Prompts, answers, commands and file contents are never recorded.</p>
</body></html>
`
}
