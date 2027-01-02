// The finish check: when Claude wants to stop, is there proof that the work is right?
// Plain functions and counts. register.js asks it once Claude has finished answering,
// and hands the text to Claude if there is something left. It never sees a call before
// it runs, and it gives up by itself, so that it can never hold Claude for good.

import { clean } from './state.js'

const MOST = 2 // how often one message can be held for a check that is open
const LARGE = 3 // edits from which a second look is worth a turn
const NAMES = 5

// Files that no test, linter or type checker looks at.
const PROSE = /\.(?:md|mdx|markdown|txt|rst|adoc|csv|svg|png|jpe?g|gif|webp|pdf)$/i
// Notes and scratch files, which are not part of the project.
const ELSEWHERE = /^\/(?:private\/)?(?:tmp|var\/folders)\/|[\\/](?:\.claude|AppData[\\/]Local[\\/]Temp)[\\/]/i

const list = (names) => names.slice(0, NAMES).join(', ') + (names.length > NAMES ? ` and ${names.length - NAMES} more` : '')

export function createFinish() {
  let edits = 0 // in code, since the person's message
  let open = new Set() // the files of those that no check has passed since
  let failing = new Set() // checks whose last run failed
  let holds = 0
  let isMoved = true // whether anything was edited or checked since the last hold
  let isLookedAt = false // whether the second look was asked for

  const reset = () => {
    edits = 0
    open = new Set()
    failing = new Set()
    holds = 0
    isMoved = true
    isLookedAt = false
  }

  return {
    /** The person asked for something new. Only this allows new holds. */
    reset,

    edited(path) {
      const file = String(path ?? '')
      if (!file || PROSE.test(file) || ELSEWHERE.test(file)) return
      edits += 1
      open.add(clean(file.split(/[\\/]/).pop()))
      isMoved = true
    },

    /** `isOk` is null when nobody can tell how the check went. */
    checked(name, isOk) {
      isMoved = true
      if (isOk === false) failing.add(name)
      else if (isOk) {
        failing.delete(name)
        open.clear()
      }
    },

    /** What is not proven, in a few words, or an empty text. */
    left() {
      if (edits === 0) return ''
      return [
        ...(failing.size > 0 ? [`${list([...failing])} failed when last run`] : []),
        ...(open.size > 0 ? [`no check has passed since the edits in ${list([...open])}`] : []),
      ].join(', and ')
    },

    /** What to tell Claude in place of letting it stop: { why, text }, or null to let it. */
    hold() {
      const left = this.left()
      if (left) {
        // Claude answered without doing anything more: it gave its reason, so take it.
        if (holds >= MOST || !isMoved) return null
        holds += 1
        isMoved = false
        return {
          why: left,
          text: [
            `Not finished yet: ${left}.`,
            'Run the narrowest test, type check or linter that covers the change, by itself and without a pipe, so that its result is clear. Fix what it finds.',
            'If none exists or it cannot run here, or the failure was there before your change, say so plainly in your answer. Never make a check weaker to pass it.',
          ].join('\n'),
        }
      }
      if (edits < LARGE || isLookedAt) return null
      isLookedAt = true
      return {
        why: 'the checks passed, so Claude takes a second look',
        text: [
          'The checks passed. That shows what they test, not that the request is done. Before you finish:',
          '1. Go through the request and name what proves each part. Do what is missing.',
          '2. Try to break it: one bad or empty input, and one state the code does not expect, such as a stop half-way or a second run.',
          '3. Use it from the outside, the way a user or other code does.',
          '4. If you wrote tests, break the code on purpose, see one fail, and put the code back.',
          'Skip what does not apply. Fix what you find and run the checks again. Then answer with the result, and with what you could not check.',
        ].join('\n'),
      }
    },
  }
}
