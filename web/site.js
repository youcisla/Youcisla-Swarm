/* Youcisla Swarm - small progressive-enhancement script.
   No network requests, no polling, no third-party code. */
(function () {
  "use strict";

  function text(value) { return value === null || value === undefined ? "" : String(value); }

  function setupNav() {
    var toggle = document.getElementById("nav-toggle");
    var nav = document.getElementById("site-nav");
    if (!toggle || !nav) return;
    function close() {
      toggle.setAttribute("aria-expanded", "false");
      nav.removeAttribute("data-open");
      nav.setAttribute("aria-hidden", "true");
    }
    function open() {
      toggle.setAttribute("aria-expanded", "true");
      nav.setAttribute("data-open", "true");
      nav.removeAttribute("aria-hidden");
    }
    toggle.addEventListener("click", function () {
      if (toggle.getAttribute("aria-expanded") === "true") close(); else open();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
        close();
        toggle.focus();
      }
    });
    document.addEventListener("click", function (event) {
      if (toggle.getAttribute("aria-expanded") !== "true") return;
      if (nav.contains(event.target) || toggle.contains(event.target)) return;
      close();
    });
  }

  function setupMetrics() {
    var metrics = window.AF_METRICS;
    if (!metrics) return;
    var nodes = document.querySelectorAll("[data-metric]");
    for (var i = 0; i < nodes.length; i++) {
      var key = nodes[i].getAttribute("data-metric");
      var value;
      if (key === "gates") {
        value = Array.isArray(metrics.gates) ? metrics.gates.length : metrics.gates;
      } else {
        value = metrics[key];
      }
      if (value !== null && value !== undefined && value !== "") nodes[i].textContent = text(value);
    }
  }

  function setupCopy() {
    var buttons = document.querySelectorAll("[data-copy]");
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function () {
        var target = document.getElementById(this.getAttribute("data-copy"));
        if (!target) return;
        var button = this;
        var status = button.parentNode.querySelector(".copy-status");
        var code = target.querySelector("code") || target;
        var payload = code.textContent;
        function say(label, message) {
          button.textContent = label;
          if (status) status.textContent = message;
          window.setTimeout(function () {
            button.textContent = "Copy";
            if (status) status.textContent = "";
          }, 2000);
        }
        function fail() {
          window.getSelection().selectAllChildren(code);
          say("Selected", "Copying is blocked. The text is selected.");
        }
        if (!navigator.clipboard || !navigator.clipboard.writeText) {
          fail();
          return;
        }
        navigator.clipboard.writeText(payload).then(function () { say("Copied", "Copied."); }, fail);
      });
    }
  }

  function setupCatalog() {
    var list = document.getElementById("record-list");
    if (!list) return;
    var items = list.querySelectorAll(".record");
    var groups = list.querySelectorAll(".group");
    var buttons = document.querySelectorAll(".filter-btn");
    var search = document.getElementById("catalog-search");
    var count = document.getElementById("result-count");
    var current = "all";

    function apply() {
      var query = (search && search.value ? search.value : "").toLowerCase().trim();
      var visible = 0;
      for (var i = 0; i < items.length; i++) {
        var item = items[i];
        var category = item.getAttribute("data-cat");
        var haystack = item.getAttribute("data-search") || "";
        var match = (current === "all" || category === current) && (!query || haystack.indexOf(query) !== -1);
        if (match) { item.removeAttribute("hidden"); visible++; } else { item.setAttribute("hidden", ""); }
      }
      for (var g = 0; g < groups.length; g++) {
        groups[g].hidden = !groups[g].querySelector(".record:not([hidden])");
      }
      if (count) {
        count.textContent = visible
          ? "Showing " + visible + " of " + items.length + "."
          : "Nothing matches. Try a shorter word, such as test, cost or plan.";
      }
    }

    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function () {
        current = this.getAttribute("data-filter") || "all";
        for (var j = 0; j < buttons.length; j++) {
          buttons[j].setAttribute("aria-pressed", buttons[j] === this ? "true" : "false");
        }
        apply();
      });
    }
    if (search) search.addEventListener("input", apply);
    apply();

    // Legacy /catalog#<id> fragments resolve to canonical pages.
    var data = document.getElementById("af-record-ids");
    if (data && window.location.hash) {
      var slug = window.location.hash.replace(/^#/, "");
      var ids = [];
      try { ids = JSON.parse(data.textContent || "[]"); } catch (error) { ids = []; }
      if (slug && ids.indexOf(slug) !== -1) {
        var target = /^af-/.test(slug) ? "/agents/" + slug : "/skills/" + slug;
        window.location.replace(target);
        return;
      }
      if (slug && count) count.textContent = "No record matches #" + slug + ". Use the list below.";
    }
  }

  // Installer command for the chosen tool.
  function setupTools() {
    var pre = document.getElementById("tool-install");
    var root = document.getElementById("tool-root");
    if (!pre || !root) return;
    var code = pre.querySelector("code");
    var base = code.textContent;
    var inputs = document.querySelectorAll('input[name="tool"]');
    function apply() {
      var picked = document.querySelector('input[name="tool"]:checked');
      code.textContent = base + (picked.value ? " --harness=" + picked.value : "");
      root.textContent = picked.getAttribute("data-root");
    }
    for (var i = 0; i < inputs.length; i++) inputs[i].addEventListener("change", apply);
    apply();
  }

  // The hero: one swift for each skill. The skills of the chosen job land on their rows.
  function setupFlock() {
    var canvas = document.getElementById("flock");
    var sky = document.getElementById("sky");
    var form = document.querySelector(".sheet");
    if (!canvas || !sky || !form || !canvas.getContext) return;
    var ctx = canvas.getContext("2d");
    var still = window.matchMedia("(prefers-reduced-motion: reduce)");
    var shades = ["#dc9c1c", "#8c5a2a", "#2b1237"];
    var birds = [], perches = {}, area = {}, width = 0, height = 0;
    var clock = 6, last = 0, frame = 0, onScreen = true;

    function random(seed) { var x = Math.sin(seed * 127.1) * 43758.5453; return x - Math.floor(x); }
    canvas.getAttribute("data-skills").split(" ").forEach(function (skill, i) {
      var depth = i % 3;
      birds.push({
        skill: skill, depth: depth, size: [11, 17, 27][depth] * (0.85 + 0.3 * random(i + 1)),
        turn: i * 2.4, reach: Math.sqrt((i + 0.5) / 41), lag: random(i + 130) * 0.7,
        beat: random(i + 170) * 6.283, x: 0, y: 0, angle: 0, land: 0
      });
    });
    birds.sort(function (a, b) { return a.depth - b.depth; });

    function swift(size, flap) {
      var side;
      ctx.beginPath();
      for (side = 1; side > -2; side -= 2) {
        var f = side * flap;
        ctx.moveTo(size, 0);
        ctx.bezierCurveTo(0.8 * size, 0.13 * side * size, 0.5 * size, 0.15 * side * size, 0.32 * size, 0.16 * side * size);
        ctx.bezierCurveTo(0.2 * size, 0.75 * f * size, -0.3 * size, 1.3 * f * size, -0.95 * size, 1.65 * f * size);
        ctx.bezierCurveTo(-0.55 * size, 1.15 * f * size, -0.3 * size, 0.7 * f * size, -0.22 * size, 0.14 * side * size);
        ctx.quadraticCurveTo(-0.6 * size, 0.1 * side * size, -1.2 * size, 0.27 * side * size);
        ctx.lineTo(-0.9 * size, 0);
        ctx.closePath();
      }
      ctx.fill();
    }

    function flockPoint(bird, time) {
      var t = (time - bird.lag) * 0.42;
      var spin = bird.turn + time * 0.22;
      return {
        x: area.x + Math.cos(t) * area.w * 0.1 + Math.cos(spin) * bird.reach * area.w * 0.39,
        y: area.y + Math.sin(2 * t) * area.h * 0.06 + Math.sin(spin) * bird.reach * area.h * 0.36
      };
    }

    function measure() {
      var box = canvas.getBoundingClientRect();
      var ratio = Math.min(window.devicePixelRatio || 1, 2);
      width = box.width;
      height = box.height;
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      var open = sky.getBoundingClientRect(), label = 34;
      area = { x: open.left - box.left + open.width / 2, y: open.top - box.top + (open.height - label) / 2, w: open.width, h: open.height - label };
      perches = {};
      var picked = form.querySelector('input[name="job"]:checked');
      var spots = form.querySelectorAll('[data-job="' + picked.value + '"] .perch');
      for (var i = 0; i < spots.length; i++) {
        var spot = spots[i].getBoundingClientRect();
        perches[spots[i].getAttribute("data-skill")] = {
          x: spot.left - box.left + spot.width / 2, y: spot.top - box.top + spot.height / 2, size: spot.width * 0.3
        };
      }
    }

    function draw(step, instant) {
      ctx.clearRect(0, 0, width, height);
      var scale = Math.max(0.62, Math.min(1.15, area.w / 560));
      birds.forEach(function (bird) {
        var perch = perches[bird.skill];
        var goal = perch || flockPoint(bird, clock);
        var pull = instant ? 1 : 1 - Math.exp(-step * (perch ? 3.2 : 4));
        var x = bird.x + (goal.x - bird.x) * pull;
        var y = bird.y + (goal.y - bird.y) * pull;
        var dx = x - bird.x, dy = y - bird.y;
        if (instant) {
          var before = flockPoint(bird, clock - 0.05);
          dx = goal.x - before.x;
          dy = goal.y - before.y;
        }
        var home = perch && (instant || Math.abs(goal.x - x) + Math.abs(goal.y - y) < 6);
        var heading = home ? -0.6 : Math.atan2(dy, dx);
        var swing = Math.atan2(Math.sin(heading - bird.angle), Math.cos(heading - bird.angle));
        bird.angle += instant ? swing : swing * Math.min(1, step * 7);
        bird.land += ((perch ? 1 : 0) - bird.land) * pull;
        bird.x = x;
        bird.y = y;
        var glide = 0.72 + 0.28 * Math.sin(clock * (7 + bird.depth) + bird.beat) * (home ? 0 : 1);
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(bird.angle);
        ctx.fillStyle = perch ? shades[2] : shades[bird.depth];
        swift(bird.size * scale * (1 - bird.land) + (perch ? perch.size : 16) * bird.land, glide);
        ctx.restore();
      });
    }

    function tick(now) {
      frame = 0;
      var step = Math.min(0.05, (now - last) / 1000 || 0.016);
      last = now;
      clock += step;
      draw(step, false);
      run();
    }
    function run() {
      if (!frame && onScreen && !still.matches) frame = window.requestAnimationFrame(tick);
    }
    function refresh(first) {
      measure();
      if (first || still.matches) draw(0, true);
      run();
    }

    form.addEventListener("change", function () { refresh(false); });
    if (window.ResizeObserver) new ResizeObserver(function () { refresh(false); }).observe(canvas);
    if (window.IntersectionObserver) {
      new IntersectionObserver(function (entries) {
        onScreen = entries[entries.length - 1].isIntersecting;
        run();
      }).observe(canvas);
    }
    if (still.addEventListener) still.addEventListener("change", function () { refresh(true); });
    refresh(true);
  }

  function init() {
    setupNav();
    setupMetrics();
    setupCopy();
    setupCatalog();
    setupTools();
    setupFlock();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
