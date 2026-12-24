// The features film: the site's own scenes, six seconds for each group.

import { animateClips } from "./site/clips.js";

const GROUP = 6, LENGTH = 33;
const rows = [...document.querySelectorAll(".feature-row")];
const end = document.getElementById("end");
const clips = animateClips(document.querySelector(".rows"));

const part = (t, from, to) => Math.min(1, Math.max(0, (t - from) / (to - from)));
const out = (p) => 1 - (1 - p) ** 4;
const show = (element, x, y, opacity) => {
  element.style.transform = `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px)`;
  element.style.opacity = opacity.toFixed(3);
};

function renderAt(t) {
  for (const clip of clips) clip.currentTime = t * 1000;
  rows.forEach((row, i) => {
    const now = t - i * GROUP;
    const isLast = i === rows.length - 1;
    row.style.visibility = now >= -0.001 && now < GROUP ? "visible" : "hidden";
    if (row.style.visibility === "hidden") return;
    const leave = part(now, GROUP - 0.3, GROUP) ** 2;
    const head = out(part(now, 0, 0.45));
    show(row.querySelector(".feature-head"), -60 * (1 - head), 0, head * (1 - leave));
    [...row.querySelectorAll("li")].forEach((card, n) => {
      const p = out(part(now, 0.05 + n * 0.1, 0.6 + n * 0.1));
      show(card, isLast ? 0 : -140 * leave, 110 * (1 - p), p * (1 - leave));
    });
  });
  const from = rows.length * GROUP;
  end.style.visibility = t >= from ? "visible" : "hidden";
  end.style.opacity = part(t, from, from + 0.3) * (1 - part(t, LENGTH - 0.3, LENGTH - 0.03));
  [...end.children].forEach((element, i) => {
    const p = out(part(t, from + i * 0.1, from + 0.55 + i * 0.1));
    show(element, 0, 50 * (1 - p), p);
  });
}

window.addEventListener("hf-seek", (event) => renderAt(event.detail.time));
window.renderAt = renderAt;
renderAt(0);
