// The work map demo: a sample conversation beside the map that the plugin draws for it.

import { NAMES, describe, history, lines } from "./workmap/draw.js";
import { picture, usualHeight } from "./workmap/picture.js";
import { SESSIONS, mapAt, place } from "./session.js";

const DRAWINGS = 8; // a second, at most

const make = (tag, className, text) => {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
};

export function setupDemo(root, { isStill, whenSeen }) {
  const find = (name) => root.querySelector("." + name);
  const chat = find("chat-log"), map = find("map-picture"), notes = find("map-lines");
  const play = find("play"), bar = find("seek");
  let session = SESSIONS[0], now = 0, isPlaying = false, isSeen = false, drawnAt = -1, last = null, next = 0, rows = [];

  const length = () => session.ends + 1;

  function choose(chosen) {
    window.clearTimeout(next);
    session = chosen;
    now = 0;
    root.querySelectorAll("[data-session]").forEach((tab) => {
      tab.setAttribute("aria-pressed", String(tab.dataset.session === session.id));
    });
    bar.max = length();
    chat.textContent = "";
    rows = [];
    const add = (at, element) => { rows.push([at, element]); chat.append(element); };
    add(0, make("p", "said", session.prompt));
    for (const step of [...session.steps].sort((a, b) => a.at - b.at)) {
      if (step.mark) continue;
      const { area, label } = place(step);
      const row = make("p", "did" + (step.by && step.call.tool !== "Agent" ? " inner" : ""));
      row.append(make("b", "", NAMES[area]), " ", make("code", "", step.call.command ?? label));
      add(step.at, row);
      if (step.note) add(step.at + step.takes, make("p", step.isBad ? "note bad" : "note", step.note));
    }
    if (session.said) {
      const said = make("p", "said", session.said.text);
      const next = rows.find(([at]) => at > session.said.at);
      add(session.said.at, said);
      if (next) next[1].before(said);
    }
    add(session.ends, make("p", "answer", session.reply));
    draw();
  }

  function draw() {
    drawnAt = now;
    const state = mapAt(session, now);
    // The plugin's picture holds numbers and fixed words only, never text from a step.
    // As wide as its place, and with room for the lines that a session adds.
    const width = Math.round(map.clientWidth);
    map.style.cssText = `aspect-ratio:auto;min-height:${usualHeight(width)}px`;
    map.innerHTML = picture(state, now * 1000, { width }).source;
    map.setAttribute("aria-label", describe(state));
    notes.textContent = "";
    for (const [text, tone] of [...lines(state, now * 1000), ...history(state)].slice(0, 7)) notes.append(make("li", tone, text));
    for (const [at, row] of rows) row.classList.toggle("in", at <= now);
    bar.value = now;
    bar.setAttribute("aria-valuetext", `${Math.round(now)} of ${Math.round(length())} seconds`);
  }

  function frame(time) {
    if (!isPlaying || !isSeen) { last = null; return; }
    if (last !== null) now = Math.min(length(), now + Math.min(0.25, (time - last) / 1000));
    last = time;
    const isOver = now >= length();
    if (isOver || now - drawnAt >= 1 / DRAWINGS) draw();
    if (isOver && SESSIONS.length > 1) {
      // On to the next session, after a moment to read the answer.
      last = null;
      next = window.setTimeout(() => {
        if (!isPlaying) return;
        choose(SESSIONS[(SESSIONS.indexOf(session) + 1) % SESSIONS.length]);
        if (isSeen) window.requestAnimationFrame(frame);
      }, 2500);
    } else window.requestAnimationFrame(frame);
  }

  function set(playing) {
    const wasRunning = isPlaying && isSeen;
    isPlaying = playing;
    play.textContent = isPlaying ? "Pause" : now >= length() ? "Play again" : "Play";
    if (isPlaying && isSeen && !wasRunning) { last = null; window.requestAnimationFrame(frame); }
  }

  root.classList.add("ready");
  root.querySelectorAll("[data-session]").forEach((tab) => {
    tab.addEventListener("click", () => {
      choose(SESSIONS.find((one) => one.id === tab.dataset.session));
      set(true);
    });
  });
  play.addEventListener("click", () => {
    if (!isPlaying && now >= length()) { now = 0; draw(); }
    set(!isPlaying);
  });
  bar.addEventListener("input", () => { set(false); now = Number(bar.value); draw(); set(false); });
  choose(session);
  if (isStill) { now = length(); draw(); }
  set(!isStill);
  whenSeen(root, 0.3, (seen) => {
    const wasSeen = isSeen;
    isSeen = seen;
    if (isPlaying && seen && !wasSeen) { last = null; window.requestAnimationFrame(frame); }
  });
}
