// Moves the "How it works" machine. scripts/site_machine.py draws it and explains the units.

const ACROSS = 2.04, DOWN = 1.02, UP = 2.5;
const LENGTH = 12;
/** Where each step button stops, in seconds. */
const STOPS = [1.2, 4.2, 7.1, 10.4];

/** How far along `time` is between two moments, from 0 to 1, with a soft start and end. */
function share(time, from, to) {
  const x = Math.min(1, Math.max(0, (time - from) / (to - from)));
  return x * x * (3 - 2 * x);
}

/** What the machine looks like at a time. All numbers are in the units of the drawing. */
export function poseAt(time) {
  const isPressing = time > 6.3 && time < 7.8;
  return {
    step: time < 2.6 ? 0 : time < 5 ? 1 : time < 8.2 ? 2 : 3,
    along: 8 + share(time, 1, 2.4) * 71 + share(time, 5, 6.1) * 66 + share(time, 8.2, 9) * 32 + share(time, 9.8, 10.9) * 50,
    drop: share(time, 3, 3.9) * 16.8,
    isTaken: time >= 3.9,
    press: isPressing ? Math.abs(Math.sin(((time - 6.3) / 1.5) * Math.PI * 3)) * 1.1 : 0,
    done: share(time, 6.5, 7.6),
    dial: -70 + 140 * share(time, 6.2, 7.8) - 140 * share(time, 8, 8.6),
    door: (share(time, 9.4, 9.8) - share(time, 11.3, 11.8)) * 27,
    hasPassed: time > 9.3 && time < 11.8,
    seen: Math.min(share(time, 0, 0.6), 1 - share(time, 11.4, 11.9)),
  };
}

/** Writes only what changed, because each write makes the browser paint again. */
function set(part, name, value) {
  if (part.getAttribute(name) !== value) part.setAttribute(name, value);
}

function draw(parts, pose) {
  const move = (part, x, y) => set(part, "transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
  const show = (part, isShown) => set(part, "display", isShown ? "inline" : "none");
  // The request passes the door once, so one copy is drawn behind the door and one before it.
  const isOut = pose.along > 180;
  for (const [name, isShown] of [["card", !isOut], ["card-out", isOut]]) {
    const card = parts[name];
    show(card, isShown);
    move(card, pose.along * ACROSS, pose.along * DOWN);
    set(card, "opacity", pose.seen.toFixed(2));
    show(card.querySelector('[data-part="chip"]'), pose.isTaken);
    set(card.querySelector('[data-part="done"]'), "opacity", pose.done.toFixed(2));
  }
  move(parts["skill-2"], 0, pose.drop * UP);
  show(parts["skill-2"], !pose.isTaken);
  move(parts.ram, 0, pose.press * UP);
  move(parts.door, 0, -pose.door * UP);
  move(parts.belt, (pose.along % 10) * ACROSS, (pose.along % 10) * DOWN);
  set(parts.dial, "transform", `rotate(${pose.dial.toFixed(1)} 14 14)`);
  show(parts.pass, pose.hasPassed);
  show(parts.wait, !pose.hasPassed);
}

export async function setupMachine(root, { isStill, whenSeen }) {
  const answer = await fetch("/machine.svg");
  if (!answer.ok) return;
  const svg = new DOMParser().parseFromString(await answer.text(), "image/svg+xml").documentElement;
  root.querySelector(".machine-picture").replaceChildren(document.importNode(svg, true));
  const parts = {};
  for (const part of root.querySelectorAll("[data-part]")) parts[part.dataset.part] ??= part;

  const play = root.querySelector(".play"), steps = [...root.querySelectorAll("li button")];
  // Starts where the still picture stands.
  let time = 3.4, last = null, isWanted = !isStill, isSeen = false, frame = 0;
  function render() {
    const pose = poseAt(time);
    draw(parts, pose);
    steps.forEach((step, n) => set(step, "aria-pressed", String(n === pose.step)));
  }
  function tick(now) {
    if (last !== null) time = (time + Math.min(0.1, (now - last) / 1000)) % LENGTH;
    last = now;
    render();
    frame = requestAnimationFrame(tick);
  }
  function run() {
    cancelAnimationFrame(frame);
    last = null;
    play.textContent = isWanted ? "Pause" : "Play";
    if (isWanted && isSeen) frame = requestAnimationFrame(tick);
  }
  play.addEventListener("click", () => { isWanted = !isWanted; run(); });
  steps.forEach((step, n) => {
    step.disabled = false;
    step.addEventListener("click", () => { isWanted = false; time = STOPS[n]; run(); render(); });
  });
  play.hidden = false;
  render();
  whenSeen(root, 0.2, (seen) => { isSeen = seen; run(); });
}
