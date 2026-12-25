// Starts the 3D map and the work map demo when they are on screen, and only then.

const still = window.matchMedia("(prefers-reduced-motion: reduce)");

/** Calls back each time an element comes on or leaves the screen. */
function whenSeen(element, share, act) {
  new IntersectionObserver((entries) => act(entries[entries.length - 1].isIntersecting), { threshold: share }).observe(element);
}

function setupHero(root) {
  const button = root.querySelector(".play");
  const line = root.querySelector(".hud-line"), stage = root.querySelector(".stage");
  let scene = null, sample, isWanted = !still.matches, isSeen = false, timers = [], isLoading = false;

  function label() {
    button.textContent = isWanted ? "Pause" : "Play";
  }
  function run() {
    timers.forEach(window.clearTimeout);
    timers = [];
    if (!scene) return;
    const isRunning = isWanted && isSeen;
    for (const animation of scene.animations) isRunning ? animation.play() : animation.pause();
    if (!isRunning) return;
    const now = (scene.animations[0].currentTime ?? 0) / 1000;
    // The line under the map changes only when the session does.
    const moments = sample.session.steps.flatMap((step) => [step.at, step.at + step.takes]).concat(0, sample.session.ends);
    const say = (time) => { line.textContent = sample.lineAt(sample.session, time + 0.01).replace(/ {2}\S+( \S+)?$/, ""); };
    say(now);
    for (const time of moments) if (time > now) timers.push(window.setTimeout(say, (time - now) * 1000, time));
  }
  async function load() {
    if (isLoading) return;
    isLoading = true;
    const [{ animateScene }, { SESSIONS, lineAt }] = await Promise.all([import("./scene.js"), import("./session.js")]);
    sample = { session: SESSIONS[1], lineAt };
    scene = animateScene(root, sample.session);
    // Starts again without an end, with a short fade over the jump back.
    scene.animations[0].onfinish = () => {
      stage.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 500 });
      for (const animation of scene.animations) animation.currentTime = 0;
      run();
    };
    run();
  }
  button.hidden = false;
  label();
  button.addEventListener("click", async () => {
    isWanted = !isWanted;
    if (!scene) await load();
    label();
    run();
  });
  whenSeen(root, 0.2, (seen) => {
    isSeen = seen;
    if (seen && isWanted) load();
    run();
  });
  if (window.matchMedia("(hover: hover)").matches && !still.matches) {
    const tilt = root.querySelector(".tilt");
    root.addEventListener("pointermove", (event) => {
      const box = root.getBoundingClientRect();
      const x = (event.clientX - box.left) / box.width - 0.5, y = (event.clientY - box.top) / box.height - 0.5;
      tilt.style.transform = `rotateX(${(-y * 9).toFixed(1)}deg) rotateY(${(x * 12).toFixed(1)}deg)`;
    });
    root.addEventListener("pointerleave", () => { tilt.style.transform = ""; });
  }
}

const hero = document.querySelector(".scene");
if (hero) setupHero(hero);

const features = document.getElementById("features");
if (features && !still.matches) {
  const button = features.querySelector(".clips-play");
  const rows = [...features.querySelectorAll(".feature-row")].map((row) => ({ row, isSeen: false, clips: null }));
  let isWanted = true, load = null;
  const run = (one) => one.clips?.forEach((clip) => (isWanted && one.isSeen ? clip.play() : clip.pause()));
  button.hidden = false;
  button.addEventListener("click", () => {
    isWanted = !isWanted;
    button.textContent = isWanted ? "Pause" : "Play";
    rows.forEach(run);
  });
  rows.forEach((one) => whenSeen(one.row, 0, async (seen) => {
    one.isSeen = seen;
    if (seen && !one.clips) {
      load ??= import("./clips.js");
      const { animateClips } = await load;
      one.clips ??= animateClips(one.row);
      // Begins near the end, so that nobody arrives at an empty picture.
      for (const clip of one.clips) clip.currentTime = 4500;
    }
    run(one);
  }));
}

const machine = document.querySelector(".machine");
if (machine) {
  const observer = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    import("./machine.js").then(({ setupMachine }) => setupMachine(machine, { isStill: still.matches, whenSeen }));
  }, { rootMargin: "300px" });
  observer.observe(machine);
}

const film = document.querySelector(".film video");
if (film) {
  let isPausedHere = false;
  if (!still.matches) {
    whenSeen(film, 0.5, (seen) => {
      if (seen && (film.currentTime === 0 || isPausedHere)) film.play().catch(() => {});
      else if (!seen && !film.paused) { isPausedHere = true; film.pause(); return; }
      isPausedHere = false;
    });
  }
  document.querySelector('a[href="#film"]')?.addEventListener("click", () => { film.play().catch(() => {}); });
}

const demo = document.getElementById("map-demo");
if (demo) {
  const observer = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    observer.disconnect();
    import("./demo.js").then(({ setupDemo }) => setupDemo(demo, { isStill: still.matches, whenSeen }));
  }, { rootMargin: "300px" });
  observer.observe(demo);
}
