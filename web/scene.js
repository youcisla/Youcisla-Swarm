// The 3D map on the home page: one bird per agent, one column per kind of work.
// Every movement is a transform or opacity animation made once for the whole
// session, so the browser's compositor plays it and no script runs per frame.
// scripts/site_home.py writes the scene itself; the film uses this file too.

import { place } from "./session.js";

const FLIGHT = 0.6; // seconds
const TALLEST = 6; // steps
const height = (count) => 8 + Math.min(count, TALLEST) * 12;
const em = (value) => value.toFixed(2) + "em";

/** One track of positions over the session, as [seconds, value] pairs. */
function stepsBy(session, bird) {
  return session.steps.filter((step) => !step.mark && (step.by ?? 0) === bird && !(bird && step.call.tool === "Agent"));
}

export function animateScene(root, session, { length = session.ends + 1.4, from = -16, to = 16 } = {}) {
  const animations = [];
  const add = (element, frames, easing = "linear") => {
    if (!element) return;
    const sorted = frames.map(([at, style], i) => [Math.min(1, Math.max(0, at / length)), i, style]);
    sorted.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const first = sorted[0][2], last = sorted[sorted.length - 1][2];
    const all = [{ offset: 0, ...first }, ...sorted.map(([offset, , style]) => ({ offset, ...style })), { offset: 1, ...last }];
    const animation = element.animate(all, { duration: length * 1000, easing, fill: "both" });
    animation.pause();
    animations.push(animation);
  };

  // The camera goes round slowly, and every column turns back to face it.
  add(root.querySelector(".cam"), [[0, { transform: turn(from) }], [length, { transform: turn(to) }]]);
  const spots = { home: { x: 0, y: 0, tops: [[0, 14]] } };
  root.querySelectorAll(".spot").forEach((spot) => {
    const { area } = spot.dataset;
    const x = Number(spot.dataset.x), y = Number(spot.dataset.y);
    const at = (angle) => ({ transform: `translate3d(${em(x)}, ${em(y)}, 0) rotateZ(${-angle}deg)` });
    add(spot, [[0, at(from)], [length, at(to)]]);

    const steps = session.steps.filter((step) => place(step).area === area).sort((a, b) => a.at - b.at);
    const tops = [[0, height(0)]];
    const lift = [], side = [], glow = [[0, { opacity: 0 }]], bad = [[0, { opacity: 0 }]];
    const frame = (time, tall) => {
      lift.push([time, { transform: `translateZ(${em(tall)})` }]);
      side.push([time, { transform: `rotateX(-90deg) scaleY(${(tall / 100).toFixed(3)})` }]);
    };
    frame(0, height(0));
    let on = -1;
    steps.forEach((step, i) => {
      const before = height(i), after = height(i + 1);
      frame(step.at, before);
      frame(step.at + 0.28, after + 4);
      frame(step.at + 0.45, after);
      tops.push([step.at, after]);
      const end = step.at + Math.max(step.takes, 0.5);
      if (step.at > on) glow.push([step.at - 0.05, { opacity: 0 }], [step.at + 0.1, { opacity: 1 }]);
      on = Math.max(on, end);
      const next = steps[i + 1];
      if (!next || next.at > on) glow.push([on, { opacity: 1 }], [on + 0.3, { opacity: 0 }]);
      if (step.isBad) bad.push([end - 0.05, { opacity: 0 }], [end + 0.15, { opacity: 1 }]);
    });
    add(spot.querySelector(".lift"), lift);
    add(spot.querySelector(".side"), side);
    spot.querySelectorAll(".glow").forEach((one) => add(one, glow));
    spot.querySelectorAll(".bad").forEach((one) => add(one, bad));
    spots[area] = { x, y, tops };
  });

  const topOf = (name, time) => {
    let tall = 0;
    for (const [at, value] of spots[name].tops) if (at <= time + 0.01) tall = value;
    return tall + 30;
  };

  root.querySelectorAll(".bird").forEach((bird, number) => {
    const steps = stepsBy(session, number);
    const start = number === 0 ? "home" : "agents";
    const task = session.steps.find((step) => step.by === number && step.call.tool === "Agent");
    // Where the bird is wanted, and when.
    const stops = steps.map((step) => ({ name: place(step).area, at: step.at, until: step.at + step.takes }));
    const ends = number === 0 ? session.ends : task ? task.at + task.takes : 0;
    const route = [];
    stops.forEach((stop, i) => {
      const last = i === 0 ? 0 : stops[i - 1].until;
      // Long enough without a tool: back to the middle to think.
      if (number === 0 && i > 0 && stop.at - last > 1.3) route.push({ name: "home", at: last + FLIGHT + 0.05 });
      route.push(stop);
    });
    route.push({ name: start, at: ends + (number === 0 ? 0.2 : 0) });

    const body = [], shadow = [], wings = [];
    let now = spots[start], name = start, heading = number === 0 ? -40 : -90;
    const put = (time, x, y, z, bank = 0, floor = z - 29) => {
      body.push([time, { transform: `translate3d(${em(x)}, ${em(y)}, ${em(z)}) rotateZ(${heading.toFixed(1)}deg) rotateX(${bank.toFixed(1)}deg)` }]);
      shadow.push([time, { transform: `translate3d(${em(x)}, ${em(y)}, ${em(floor)})` }]);
    };
    put(0, now.x, now.y, topOf(name, 0));
    wings.push([0, 14]);
    for (const { name: next, at } of route) {
      if (next === name) continue;
      const goal = spots[next];
      const [dx, dy] = [goal.x - now.x, goal.y - now.y];
      const wanted = (Math.atan2(dy, dx) * 180) / Math.PI;
      const by = ((((wanted - heading) % 360) + 540) % 360) - 180;
      const leave = at - FLIGHT;
      const [z0, z1] = [topOf(name, leave), topOf(next, at)];
      put(leave, now.x, now.y, z0);
      wings.push([leave, 14]);
      const first = heading;
      for (let i = 1; i <= 12; i++) {
        const p = i / 12;
        const eased = p < 0.5 ? 2 * p * p : 1 - 2 * (1 - p) * (1 - p);
        heading = first + by * Math.min(1, p * 2.4);
        put(leave + FLIGHT * p, now.x + dx * eased, now.y + dy * eased, z0 + (z1 - z0) * eased + Math.sin(Math.PI * eased) * 46, -Math.sin(Math.PI * p) * Math.sign(by) * 24, z0 + (z1 - z0) * eased - 29);
        wings.push([leave + FLIGHT * p, i === 12 ? 14 : i % 4 < 2 ? 42 : -30]);
      }
      heading = first + by;
      now = goal;
      name = next;
    }
    add(bird, body);
    add(root.querySelectorAll(".shade")[number], shadow);
    const [left, right] = bird.querySelectorAll(".wing");
    add(left, wings.map(([time, angle]) => [time, { transform: `rotateX(${-angle}deg)` }]));
    add(right, wings.map(([time, angle]) => [time, { transform: `rotateX(${angle}deg)` }]));
    if (number > 0) {
      const seen = task
        ? [[task.at - 0.1, { opacity: 0 }], [task.at + 0.2, { opacity: 1 }], [ends, { opacity: 1 }], [ends + 0.3, { opacity: 0 }]]
        : [[0, { opacity: 0 }]];
      // Opacity would flatten the bird's two wings into one plane, so it grows instead.
      add(bird.querySelector(".body"), seen.map(([time, { opacity }]) => [time, { scale: opacity ? 1.05 : 0 }]));
      add(root.querySelectorAll(".shade")[number].firstElementChild, seen);
    }
  });
  return { animations, length };
}

function turn(angle) {
  return `rotateX(52deg) rotateZ(${angle}deg)`;
}
