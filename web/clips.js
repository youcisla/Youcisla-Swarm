// The short scenes that show each feature. scripts/site_features.py writes the
// shapes and their moments (data-k); this file makes one looping animation for
// each shape. They use transform and opacity only and stop when off screen.

const LENGTH = 6; // seconds
const EASE = "cubic-bezier(0.3, 0, 0.2, 1)";

/** "0:o0 y12;1.2:o1 y0" becomes keyframes. X and Y scale along one side. */
function frames(moments) {
  return moments.split(";").map((moment) => {
    const [at, list] = moment.split(":");
    const has = { x: 0, y: 0, s: 1, X: 1, Y: 1 };
    let opacity = 1;
    for (const change of list.split(" ")) {
      const value = Number(change.slice(1));
      if (change[0] === "o") opacity = value;
      else has[change[0]] = value;
    }
    const transform = `translate(${has.x}em, ${has.y}em) scale(${has.s * has.X}, ${has.s * has.Y})`;
    return { offset: Math.min(1, Number(at) / LENGTH), opacity, transform, easing: EASE };
  });
}

/** Paused animations for one scene, or for a page of them. */
export function animateClips(root) {
  return [...root.querySelectorAll("[data-k]")].map((shape) => {
    const animation = shape.animate(frames(shape.dataset.k), { duration: LENGTH * 1000, iterations: Infinity });
    animation.pause();
    return animation;
  });
}
