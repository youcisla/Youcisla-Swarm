---
name: usable-by-everyone
description: "Check the accessibility of a page or app: keyboard, screen reader, zoom and contrast. Use when building or reviewing a user interface, or when people cannot use a page without a mouse or without seeing it."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
tags: [youcisla-swarm, accessibility, a11y, keyboard, contrast]
---

# Usable by Everyone

Some people do not use a mouse, do not see the screen, or need it larger. Test it
the way they use it.

## Procedure

### 1 - Use the right element

A `<button>` already works with a keyboard and a screen reader. A clickable
`<div>` does not. Use links to go somewhere, buttons to do something, labels for
fields, and headings in order. Add ARIA only when no element fits.

### 2 - Put the mouse away

Use Tab, Shift+Tab, Enter, Space, Escape and the arrow keys. Reach every control,
always see where you are, follow a sensible order, and never get stuck. A dialog
takes the focus, closes with Escape, and gives the focus back.

### 3 - Check what a screen reader says

Look at the browser's accessibility tree, or listen. Every control has a name that
makes sense alone. Pictures have a text, or an empty one if they only decorate.
Errors and changes are announced, not only shown.

### 4 - Check what the eye sees

- Contrast of at least 4.5:1 for text, and 3:1 for large text and controls.
- Nothing is told by color alone.
- At 200% zoom, and at 320 pixels wide, nothing is cut off or overlaps.
- Movement stops for people who asked for less of it.

### 5 - Run a tool, and do not stop there

An automatic checker finds missing names and low contrast. It cannot tell whether
the order or the words make sense. Report both kinds of check.

## Example

```html
<!-- Before: no keyboard, no name -->
<div class="icon-x" onclick="closeMenu()"></div>

<!-- After -->
<button type="button" aria-label="Close menu" onclick="closeMenu()">
  <svg aria-hidden="true">...</svg>
</button>
```

## Anti-patterns

- Removing the focus outline and putting nothing in its place.
- A placeholder used as the label. It goes away as soon as someone types.
- Calling a page accessible because a tool gave it 100.

## Composes With

- `design-language` for colors and spacing.
- `chrome-devtools-mcp-bridge` to inspect the running page.

## Verification Checklist

- [ ] Every action was done with the keyboard alone.
- [ ] Each control has a name that makes sense.
- [ ] Contrast and zoom were measured, not guessed.
- [ ] The report says what no person has tried yet.
