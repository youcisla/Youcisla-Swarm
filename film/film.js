// The whole film is a function of time, so every frame can be drawn on its own.
// The map, the finder and the 3D scene are the site's own code, not a copy.

import { NAMES } from "./site/workmap/draw.js";
import { picture } from "./site/workmap/picture.js";
import { animateScene } from "./site/scene.js";
import { SESSIONS, lineAt, mapAt, place } from "./site/session.js";

const LENGTH = 28;
const WORLD = 4.2, FAST = 1.45; // when the 3D map starts, and how much faster than on the site
const DARK = 17.3, BACK = 24.2;
const [bug, research] = SESSIONS;
const $ = (id) => document.getElementById(id);

const part = (t, from, to) => Math.min(1, Math.max(0, (t - from) / (to - from)));
const out = (p) => 1 - (1 - p) ** 4;
const both = (p) => (p < 0.5 ? 8 * p ** 4 : 1 - 8 * (1 - p) ** 4);
const mix = (a, b, p) => a + (b - a) * p;
const move = (element, x, y, scale = 1, opacity = 1) => {
  element.style.transform = `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px) scale(${scale.toFixed(4)})`;
  element.style.opacity = opacity.toFixed(3);
  element.style.visibility = opacity > 0 ? "visible" : "hidden";
};

// The 3D scene runs on film time: HyperFrames sets the same time on its animations.
const at = (seconds) => WORLD + seconds / FAST;
const filmed = {
  ...research, ends: at(research.ends),
  steps: research.steps.map((step) => ({ ...step, at: at(step.at), takes: step.takes / FAST })),
};
const scene = animateScene($("stage"), filmed, { length: LENGTH, from: -8, to: 8 });

const SAYS = [
  [WORLD + 0.5, "It picks the method"],
  [at(3.6), "Then sends agents to find out"],
  [at(8.6), "Each bird is an agent at work"],
  [at(14.8), "And writes down the answer"],
  [DARK + 0.4, null],
].map(([from, text]) => {
  if (!text) return { from };
  const element = document.createElement("p");
  element.textContent = text;
  $("says").append(element);
  return { from, element };
});

const found = window.findSkills(research.prompt).map((skill, i) => {
  const item = document.createElement("li"), link = document.createElement("a");
  const name = document.createElement("b"), text = document.createElement("span");
  if (i === 0) link.setAttribute("aria-current", "true");
  name.textContent = skill.id;
  text.textContent = skill.text;
  link.append(name, text);
  item.append(link);
  $("matches").append(item);
  return item;
});

const rows = [];
const say = (from, className, ...parts) => {
  const row = document.createElement("p");
  row.className = className;
  row.append(...parts);
  $("chat").append(row);
  rows.push([from, row]);
};
say(0, "said", bug.prompt);
for (const step of bug.steps) {
  const name = document.createElement("b"), what = document.createElement("code");
  const { area, label } = place(step);
  name.textContent = NAMES[area];
  what.textContent = step.call.command ?? label;
  say(step.at, "did", name, " ", what);
}
const NOTES = [
  [0, "A test for the bug", ""], [10.9, "The test fails, so the bug is real", "bad"],
  [12.3, "Now the fix", ""], [16.7, "14 tests pass", "good"],
];

function renderAt(t) {
  for (const animation of scene.animations) animation.currentTime = t * 1000;

  // 1. A request, and the skills that fit it.
  const typed = Math.round(research.prompt.length * part(t, 0.4, 1.8));
  $("typed").textContent = research.prompt.slice(0, typed);
  $("caret").style.visibility = t < 2.1 && (t < 1.8 || t % 0.5 < 0.25) ? "visible" : "hidden";
  const up = both(part(t, WORLD - 0.6, WORLD + 0.4));
  const leave = part(t, DARK - 0.2, DARK + 0.3);
  move(document.querySelector(".ask"), mix(0, -150, up), mix(0, -190, up), mix(1, 0.42, up), part(t, 0, 0.3) * (1 - leave));
  move($("fits"), 0, mix(0, 60, up), 1, part(t, 1.9, 2.1) * (1 - part(t, WORLD - 0.5, WORLD - 0.15)));
  found.forEach((item, i) => {
    const p = out(part(t, 1.95 + i * 0.12, 2.5 + i * 0.12));
    move(item, 0, mix(70, 0, p), 1, Math.min(1, p * 1.5));
  });

  // 2. The 3D map comes up, then the camera dives into its floor.
  const rise = out(part(t, WORLD - 0.45, WORLD + 0.7));
  const dive = part(t, DARK - 0.55, DARK + 0.15) ** 3;
  move($("world"), mix(0, -340, dive), mix(900, 0, rise) + 60 * dive, mix(0.8, 1, rise) * mix(1, 7, dive), t < WORLD - 0.45 || t > DARK + 0.2 ? 0 : 1);
  SAYS.forEach(({ from, element }, i) => {
    if (!element) return;
    const p = out(part(t, from, from + 0.5)), q = part(t, SAYS[i + 1].from - 0.2, SAYS[i + 1].from);
    move(element, 0, mix(50, 0, p) - 30 * q, 1, Math.min(p, 1 - q) * (1 - part(t, DARK - 0.4, DARK - 0.1)));
  });
  $("line").textContent = lineAt(research, Math.max(0, (t - WORLD) * FAST)).replace(/ {2}\S+( \S+)?$/, "");
  move($("line"), 0, mix(60, 0, rise), 1, rise * (1 - part(t, DARK - 0.4, DARK - 0.1)));

  // 3. The work map, drawn by the plugin's code.
  const now = mix(7.2, bug.ends + 0.4, part(t, DARK + 0.5, BACK - 0.9));
  move($("dark"), 0, 0, 1, part(t, DARK - 0.32, DARK - 0.08) * (t < BACK + 0.8 ? 1 : 0));
  if (t >= DARK - 0.1 && t < BACK + 0.8) {
    $("picture").innerHTML = picture(mapAt(bug, now), now * 1000, { width: 560 }).source;
    for (const [from, row] of rows) row.classList.toggle("in", from <= now);
    const [, text, tone] = NOTES.filter(([from]) => from <= now).pop();
    $("step").textContent = text;
    $("step").className = tone;
  }
  const open = out(part(t, DARK + 0.05, DARK + 0.75));
  move(document.querySelector(".window"), 0, mix(160, 0, open), mix(0.92, 1, open), open);
  move(document.querySelector(".dark h2"), 0, mix(60, 0, open), 1, open);
  move($("step"), 0, 0, 1, part(t, DARK + 0.4, DARK + 0.7));

  // The last frame is the empty sky of the first one, so the film can repeat.
  $("all").style.opacity = 1 - part(t, LENGTH - 0.5, LENGTH - 0.05);

  // 4. The sky opens again, and the bird lands on the name.
  const sky = both(part(t, BACK - 0.35, BACK + 0.55));
  $("end").style.visibility = sky > 0 ? "visible" : "hidden";
  $("end").style.clipPath = `circle(${(sky * 1150).toFixed(1)}px at 960px 285px)`;
  const land = out(part(t, BACK - 0.1, BACK + 0.9));
  $("logo").style.transform = `translate(${mix(-420, 0, land).toFixed(1)}px, ${mix(260, 0, land).toFixed(1)}px) rotate(${mix(40, 0, land).toFixed(2)}deg)`;
  [...$("end").children].slice(1).forEach((element, i) => {
    const p = out(part(t, BACK + 0.25 + i * 0.14, BACK + 0.85 + i * 0.14));
    move(element, 0, mix(50, 0, p), 1, p);
  });
  move($("sample"), 0, 0, 1, part(t, WORLD, WORLD + 0.4) * (1 - part(t, BACK - 0.35, BACK)));
  $("sample").style.color = t > DARK ? "#d3bfe0" : "";
}

window.addEventListener("hf-seek", (event) => renderAt(event.detail.time));
window.renderAt = renderAt;
renderAt(0);
