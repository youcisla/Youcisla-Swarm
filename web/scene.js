/* Youcisla Swarm - the 3D flock and the 3D skill map.
   Hand-written WebGL 2. No network requests, no third-party code. */
(function () {
  "use strict";

  var still = window.matchMedia("(prefers-reduced-motion: reduce)");
  var paused = false, scenes = [];
  function moving() { return !still.matches && !paused; }

  // ----- small vector and matrix helpers (column-major, as WebGL reads them) -----
  function sub(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
  function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  function unit(a) { var n = Math.sqrt(dot(a, a)) || 1; return [a[0] / n, a[1] / n, a[2] / n]; }
  function mix(a, b, t) { return a + (b - a) * t; }
  function mix3(a, b, t) { return [mix(a[0], b[0], t), mix(a[1], b[1], t), mix(a[2], b[2], t)]; }
  function rgb(hex) { var n = parseInt(hex.slice(1), 16); return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]; }
  function times(a, b) {
    var out = new Float32Array(16);
    for (var c = 0; c < 4; c++) for (var r = 0; r < 4; r++) {
      out[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    }
    return out;
  }
  function random(seed) { var x = Math.sin(seed * 127.1) * 43758.5453; return x - Math.floor(x); }

  /** Places a bird: nose along `ahead`, back towards `up`, rolled by `bank`. */
  function pose(at, ahead, up, bank, size) {
    var f = unit(ahead), s = unit(cross(f, up)), u = cross(s, f);
    var c = Math.cos(bank), n = Math.sin(bank);
    var side = [s[0] * c + u[0] * n, s[1] * c + u[1] * n, s[2] * c + u[2] * n];
    var top = cross(side, f);
    return new Float32Array([
      f[0] * size, f[1] * size, f[2] * size, 0, top[0] * size, top[1] * size, top[2] * size, 0,
      side[0] * size, side[1] * size, side[2] * size, 0, at[0], at[1], at[2], 1
    ]);
  }

  // ----- WebGL plumbing -----
  var SOLID = [
    "in vec3 at; in float wing; uniform mat4 view, model; uniform float flap; out vec3 spot;" +
    "void main() { vec3 p = at; p.y += flap * pow(wing, 1.5) * 1.15; p.z *= 1.0 - 0.28 * abs(flap) * wing;" +
    "vec4 w = model * vec4(p, 1.0); spot = w.xyz; gl_Position = view * w; }",
    "in vec3 spot; uniform vec3 color, haze, light, eye; uniform float fade; out vec4 ink;" +
    "void main() { vec3 n = normalize(cross(dFdx(spot), dFdy(spot))); if (dot(n, eye) < 0.0) n = -n;" +
    "float l = max(dot(n, light), 0.0); vec3 c = color * (0.6 + 0.62 * l) + 0.1 * pow(l, 6.0);" +
    "ink = vec4(mix(c, haze, fade), 1.0); }"
  ];
  var LAND = [
    "in vec3 at; in vec3 normal; uniform mat4 view; out vec3 spot; out vec3 face;" +
    "void main() { spot = at; face = normal; gl_Position = view * vec4(at, 1.0); }",
    "in vec3 spot; in vec3 face; uniform vec3 light; out vec4 ink;" +
    "vec3 tint(float b) { return b < 1.0 ? vec3(.169,.071,.216) : b < 2.0 ? vec3(.29,.135,.38) : b < 3.0 ? vec3(.38,.17,.44) :" +
    "b < 4.0 ? vec3(.50,.20,.46) : b < 5.0 ? vec3(.64,.24,.44) : b < 6.0 ? vec3(.78,.28,.38) : b < 7.0 ? vec3(.91,.33,.31) : vec3(1.,.44,.30); }" +
    "float rule(float v, float width) { float d = abs(fract(v - 0.5) - 0.5) / max(fwidth(v), 1e-4); return 1.0 - smoothstep(width - 0.5, width + 0.7, d); }" +
    "void main() { float level = spot.y / 0.3 + 0.75; float sea = 1.0 - smoothstep(0.95, 1.05, level);" +
    "vec3 c = tint(floor(level)) * mix(0.62 + 0.55 * max(dot(normalize(face), light), 0.0), 1.0, sea);" +
    "c = mix(c, vec3(1.0, .82, .62), rule(level, 0.6) * 0.42 * step(0.6, level));" +
    "float edge = 1.0 - smoothstep(0.72, 1.0, max(abs(spot.x) / 11.5, abs(spot.z) / 8.5));" +
    "c = mix(c, vec3(.52, .36, .62), sea * edge * 0.3 * max(rule(spot.x / 1.5, 0.3), rule(spot.z / 1.5, 0.3)));" +
    "ink = vec4(c, 1.0) * mix(edge, 1.0, 1.0 - sea); }"
  ];
  var LINE = [
    "in vec3 at; in vec3 next; in vec2 side; uniform mat4 view; uniform vec2 size; uniform float width; out float along;" +
    "void main() { vec4 a = view * vec4(at, 1.0), b = view * vec4(next, 1.0);" +
    "vec2 d = normalize((b.xy / b.w - a.xy / a.w) * size + 1e-5); along = side.y;" +
    "a.xy += vec2(-d.y, d.x) * side.x * width / size * a.w; gl_Position = a; }",
    "in float along; uniform vec4 color; uniform float clock; out vec4 ink;" +
    "void main() { float pulse = clock < 0.0 ? 0.0 : pow(1.0 - fract(clock - along), 7.0);" +
    "float a = min(1.0, color.a + pulse); ink = vec4(mix(color.rgb, vec3(1.0), pulse) * a, a); }"
  ];

  function program(gl, source) {
    var made = gl.createProgram();
    [gl.VERTEX_SHADER, gl.FRAGMENT_SHADER].forEach(function (kind, i) {
      var shader = gl.createShader(kind);
      gl.shaderSource(shader, "#version 300 es\nprecision highp float;\n" + source[i]);
      gl.compileShader(shader);
      gl.attachShader(made, shader);
    });
    gl.linkProgram(made);
    if (!gl.getProgramParameter(made, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(made) || "shader");
    var spots = {};
    return { id: made, at: function (name) {
      if (!(name in spots)) spots[name] = gl.getUniformLocation(made, name);
      return spots[name];
    } };
  }

  /** Vertices as one interleaved list. `parts` is [[attribute, length], ...]. */
  function mesh(gl, shader, data, parts, index) {
    var vao = gl.createVertexArray(), stride = 0, offset = 0;
    parts.forEach(function (part) { stride += part[1]; });
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    parts.forEach(function (part) {
      var spot = gl.getAttribLocation(shader.id, part[0]);
      if (spot >= 0) {
        gl.enableVertexAttribArray(spot);
        gl.vertexAttribPointer(spot, part[1], gl.FLOAT, false, stride * 4, offset * 4);
      }
      offset += part[1];
    });
    if (index) {
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(index), gl.STATIC_DRAW);
    }
    var count = index ? index.length : data.length / stride;
    return function () {
      gl.bindVertexArray(vao);
      if (index) gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, 0);
      else gl.drawArrays(gl.TRIANGLES, 0, count);
    };
  }

  /** The swift of the logo as a solid: x to the nose, y up, z along the wings. */
  function swift(gl, shader) {
    var out = [];
    function tri(a, b, c) { [a, b, c].forEach(function (p) { out.push(p[0], p[1], p[2], p[3] || 0); }); }
    function quad(a, b, c, d) { tri(a, b, c); tri(a, c, d); }
    var rings = [[1, 0], [0.78, 0.1], [0.34, 0.18], [-0.25, 0.15], [-0.85, 0.05]];
    for (var i = 0; i < 4; i++) for (var k = 0; k < 6; k++) {
      var points = [[i, k], [i + 1, k], [i + 1, k + 1], [i, k + 1]].map(function (p) {
        var ring = rings[p[0]], turn = p[1] * Math.PI / 3;
        return [ring[0], Math.sin(turn) * ring[1], Math.cos(turn) * ring[1]];
      });
      quad(points[0], points[1], points[2], points[3]);
    }
    var front = [[0.36, 0.08], [0.32, 0.5], [0.08, 0.95], [-0.36, 1.36], [-0.95, 1.65]];
    var back = [[-0.24, 0.08], [-0.2, 0.5], [-0.32, 0.92], [-0.6, 1.3], [-0.96, 1.66]];
    [1, -1].forEach(function (s) {
      function p(list, n, lift) { return [list[n][0], lift, list[n][1] * s, list[n][1] / 1.65]; }
      for (var n = 0; n < 4; n++) quad(p(front, n, 0.05), p(front, n + 1, 0.05), p(back, n + 1, 0), p(back, n, 0));
      tri([-0.6, 0.02, 0], [-1.25, 0.03, 0.3 * s], [-0.95, 0.03, 0]);
      tri([-0.6, 0.02, 0], [-0.6, 0.02, 0.09 * s], [-1.25, 0.03, 0.3 * s]);
    });
    return mesh(gl, shader, out, [["at", 3], ["wing", 1]]);
  }

  /** Runs `draw(step)` while the canvas is on screen and motion is allowed. */
  function scene(canvas, limit, draw, resize) {
    var gl = canvas.getContext("webgl2", { antialias: true, alpha: true, premultipliedAlpha: true });
    if (!gl) return null;
    var frame = 0, last = 0, shown = false;
    var self = { gl: gl, width: 0, height: 0, refresh: refresh, wake: wake };
    function tick(now) {
      frame = 0;
      var step = Math.min(0.05, (now - last) / 1000);
      last = now;
      draw(moving() ? step : 0);
      if (moving()) wake();
    }
    function wake() { if (!frame && shown) frame = window.requestAnimationFrame(tick); }
    function refresh() {
      var box = canvas.getBoundingClientRect(), ratio = Math.min(window.devicePixelRatio || 1, limit);
      if (!box.width) return;
      self.width = box.width;
      self.height = box.height;
      var w = Math.round(box.width * ratio), h = Math.round(box.height * ratio);
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      gl.viewport(0, 0, w, h);
      resize();
      wake();
    }
    canvas.addEventListener("webglcontextlost", function () { shown = false; canvas.style.visibility = "hidden"; });
    self.start = function () {
      gl.enable(gl.DEPTH_TEST);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      new ResizeObserver(refresh).observe(canvas);
      new IntersectionObserver(function (entries) {
        shown = entries[entries.length - 1].isIntersecting;
        wake();
      }).observe(canvas);
      scenes.push(self);
    };
    return self;
  }

  // ----- The hero: one swift for each skill. The skills of the chosen job land on their rows. -----
  function setupFlock() {
    var canvas = document.getElementById("flock");
    var sky = document.getElementById("sky");
    var form = document.querySelector(".sheet");
    if (!canvas || !sky || !form) return;
    var DEEP = 900, sun = rgb("#ffc21a"), plum = rgb("#2b1237"), coral = rgb("#ff4f38");
    var area = {}, perches = {}, view = null, clock = 6.5, first = true, pointer = null;
    var skills = canvas.getAttribute("data-skills").split(" ");
    var birds = skills.map(function (skill, i) {
      // Points spread evenly in a ball, so the flock has a front, a back and a middle.
      var y = 1 - 2 * (i + 0.5) / skills.length, r = Math.sqrt(1 - y * y), turn = i * 2.39996;
      var reach = 0.45 + 0.55 * random(i + 3);
      return {
        skill: skill, spread: [Math.cos(turn) * r * reach, y * reach, Math.sin(turn) * r * reach],
        lag: random(i + 130) * 0.9, beat: random(i + 170) * 6.283, size: 19 + 8 * random(i + 1),
        color: i % 7 === 3 ? coral : plum, at: [0, 0, 0], ahead: [1, 0, 0], bank: 0, land: 0, push: [0, 0]
      };
    });
    var stage = scene(canvas, 2, draw, measure);
    if (!stage) return;
    var gl = stage.gl, solid = program(gl, SOLID), body = swift(gl, solid);

    function path(t) {
      return [
        area.x + Math.sin(t * 0.52) * area.w * 0.23, area.y + Math.sin(t * 1.04 + 0.6) * area.h * 0.1,
        (Math.cos(t * 0.52) * 240 - 110) * area.deep
      ];
    }
    function place(bird, t) {
      var c = path(t - bird.lag), a = t * 0.17, b = bird.spread, breath = 1 + 0.22 * Math.sin(t * 0.6 + b[0] * 2);
      return [
        c[0] + (b[0] * Math.cos(a) + b[2] * Math.sin(a)) * area.w * 0.42 * breath,
        c[1] + (b[1] + 0.25 * Math.sin(t * 0.8 + b[0] * 3)) * area.h * (0.3 + 0.1 * area.deep),
        c[2] + (b[2] * Math.cos(a) - b[0] * Math.sin(a)) * 420 * area.deep
      ];
    }
    function measure() {
      var box = canvas.getBoundingClientRect(), open = sky.getBoundingClientRect(), w = stage.width, h = stage.height;
      function local(rect) { return [rect.left - box.left + rect.width / 2 - w / 2, h / 2 - (rect.top - box.top + rect.height / 2), 0]; }
      // One unit is one CSS pixel at depth zero, so birds can land on page elements.
      view = new Float32Array([2 / w, 0, 0, 0, 0, 2 / h, 0, 0, 0, 0, -1 / 2000, -1 / DEEP, 0, 0, 0, 1]);
      var middle = local(open);
      area = { x: middle[0], y: middle[1] - (open.width < 560 ? -14 : -4), w: open.width, h: open.height - 34, deep: Math.min(1, open.width / 560) };
      perches = {};
      var picked = form.querySelector('input[name="job"]:checked');
      form.querySelectorAll('[data-job="' + picked.value + '"] .perch').forEach(function (perch) {
        var rect = perch.getBoundingClientRect();
        perches[perch.getAttribute("data-skill")] = { at: local(rect), size: rect.width * 0.23 };
      });
    }
    function draw(step) {
      if (!view) return;
      var jump = first || !moving();
      first = false;
      clock += step;
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(solid.id);
      gl.uniformMatrix4fv(solid.at("view"), false, view);
      gl.uniform3fv(solid.at("light"), unit([-0.45, 0.75, 0.6]));
      gl.uniform3fv(solid.at("eye"), [0, 0, 1]);
      gl.uniform3fv(solid.at("haze"), sun);
      var scale = Math.max(0.62, Math.min(1.15, area.w / 560));
      birds.forEach(function (bird) {
        var perch = perches[bird.skill], goal = perch ? perch.at : place(bird, clock);
        var pull = jump ? 1 : 1 - Math.exp(-step * (perch ? 3 : 4.5));
        if (!perch) {
          var dx = 0, dy = 0;
          if (pointer) {
            dx = bird.at[0] - pointer[0];
            dy = bird.at[1] - pointer[1];
            var far = Math.sqrt(dx * dx + dy * dy) || 1, force = Math.max(0, 150 - far) * 1.5 / far;
            dx *= force;
            dy *= force;
          }
          bird.push = [mix(bird.push[0], dx, Math.min(1, step * 5)), mix(bird.push[1], dy, Math.min(1, step * 5))];
          goal = [goal[0] + bird.push[0], goal[1] + bird.push[1], goal[2]];
        }
        var before = bird.at;
        bird.at = mix3(before, goal, pull);
        var gap = sub(goal, bird.at), home = perch && (jump || dot(gap, gap) < 60);
        var speed = jump ? sub(goal, place(bird, clock - 0.05)) : sub(bird.at, before);
        speed[2] *= 0.12; // seen from the side or below, not end-on
        var ahead = home ? [0.8, 0.6, 0.05] : dot(speed, speed) > 1e-6 ? unit(speed) : bird.ahead;
        var turn = bird.ahead[0] * ahead[1] - bird.ahead[1] * ahead[0];
        bird.ahead = jump ? ahead : unit(mix3(bird.ahead, ahead, Math.min(1, step * 6)));
        bird.bank = jump ? 0 : mix(bird.bank, home ? 0 : Math.max(-0.9, Math.min(0.9, turn * 1.6)), Math.min(1, step * 5));
        bird.land = mix(bird.land, perch ? 1 : 0, pull);
        var size = mix(bird.size * scale, perch ? perch.size : 17, bird.land);
        var glide = Math.sin(clock * 1.1 + bird.beat) > 0.35 ? 0.25 : 1;
        var flap = home ? 0.1 : 0.16 + 0.5 * glide * Math.sin(clock * 9 + bird.beat);
        gl.uniform1f(solid.at("flap"), flap);
        gl.uniform3fv(solid.at("color"), bird.color);
        gl.uniform1f(solid.at("fade"), Math.max(0, Math.min(0.72, (60 - bird.at[2]) / 950)) * (1 - bird.land));
        gl.uniformMatrix4fv(solid.at("model"), false, pose(bird.at, bird.ahead, [0, 0.5, 0.87], bird.bank, size));
        body();
      });
    }
    form.addEventListener("change", function () { measure(); stage.wake(); });
    var hero = canvas.parentNode;
    hero.addEventListener("pointermove", function (event) {
      if (event.pointerType === "touch") return;
      var box = canvas.getBoundingClientRect();
      pointer = [event.clientX - box.left - box.width / 2, box.height / 2 - (event.clientY - box.top)];
    });
    hero.addEventListener("pointerleave", function () { pointer = null; });
    stage.start();
    document.documentElement.classList.add("flying");
  }

  // ----- The skill map: a peak for each skill, a line where one skill names another. -----
  var ISLANDS = [[-6.2, -2.9], [-0.3, -5], [0.1, 0.9], [5.7, -3.8], [6.1, 2.3], [-5.5, 3.6], [0.4, 6.1]];

  function setupMap() {
    var root = document.getElementById("map-stage");
    var source = document.getElementById("map-data");
    if (!root || !source || !window.WebGL2RenderingContext) return;
    root.hidden = false;
    // Built only when the reader comes near it.
    var watch = new IntersectionObserver(function (entries) {
      if (!entries[entries.length - 1].isIntersecting) return;
      watch.disconnect();
      try { buildMap(root, JSON.parse(source.textContent)); } catch (error) { root.hidden = true; }
    }, { rootMargin: "500px" });
    watch.observe(root);
  }

  function buildMap(root, data) {
    var canvas = root.querySelector("canvas"), names = root.querySelector(".map-names");
    var stage = scene(canvas, 1.75, draw, function () { frameAll(); });
    if (!stage) { root.hidden = true; return; }
    var gl = stage.gl, solid = program(gl, SOLID), land = program(gl, LAND), line = program(gl, LINE);
    var body = swift(gl, solid), sun = rgb("#ffc21a"), white = [1, 1, 1], coral = rgb("#ff4f38");
    var light = unit([-0.5, 0.75, 0.35]), byId = {}, clock = 0, view = null, eye = null;
    var focus = -1, hover = null, chosen = null, touched = false;
    var cam = { yaw: 0, pitch: 0.82, far: 26, at: [0, 0, 0] }, goal = { yaw: 0, pitch: 0.82, far: 26, at: [0, 0, 0] };

    var skills = data.map(function (row) {
      var island = ISLANDS[row.group], n = row.place, turn = n * 2.39996 + row.group, r = n ? 0.84 * Math.sqrt(n) : 0;
      var skill = {
        id: row.id, text: row.text, group: row.group, core: row.core, links: row.links, from: [],
        x: island[0] + Math.cos(turn) * r * 1.12, z: island[1] + Math.sin(turn) * r * 0.92,
        tall: 0.55 + 1.75 * (row.lines - 60) / 60, beat: random(n + row.group * 9) * 6.283, lift: 0
      };
      byId[row.id] = skill;
      return skill;
    });
    function height(x, z) {
      var base = 0, peak = 0;
      for (var i = 0; i < skills.length; i++) {
        var s = skills[i], d = (x - s.x) * (x - s.x) + (z - s.z) * (z - s.z);
        if (d > 9) continue;
        base += Math.exp(-d / 0.75);
        peak += Math.pow(s.tall * Math.exp(-d / 0.26), 3);
      }
      return 0.62 * (1 - Math.exp(-base * 1.5)) + Math.cbrt(peak);
    }
    skills.forEach(function (s) {
      s.top = height(s.x, s.z);
      s.bird = [s.x, s.top + 0.62, s.z];
      s.links.forEach(function (id) { byId[id].from.push(s.id); });
    });

    // The ground
    var COLS = 230, ROWS = 170, grid = [], index = [], heights = [];
    function spot(c, r) { return [-11.5 + 23 * c / COLS, -8.5 + 17 * r / ROWS]; }
    for (var r = 0; r <= ROWS; r++) for (var c = 0; c <= COLS; c++) {
      var p = spot(c, r);
      heights.push(height(p[0], p[1]));
    }
    function level(c, r) { return heights[Math.max(0, Math.min(ROWS, r)) * (COLS + 1) + Math.max(0, Math.min(COLS, c))]; }
    for (r = 0; r <= ROWS; r++) for (c = 0; c <= COLS; c++) {
      p = spot(c, r);
      grid.push(p[0], level(c, r), p[1], (level(c - 1, r) - level(c + 1, r)) / 0.2, 1, (level(c, r - 1) - level(c, r + 1)) / 0.2);
      if (r < ROWS && c < COLS) {
        var a = r * (COLS + 1) + c, b = a + COLS + 1;
        index.push(a, b, a + 1, a + 1, b, b + 1);
      }
    }
    var ground = mesh(gl, land, grid, [["at", 3], ["normal", 3]], index);

    function ribbon(points) {
      var out = [];
      for (var i = 0; i + 1 < points.length; i++) {
        var p = points[i], q = points[i + 1], after = points[Math.min(i + 2, points.length - 1)];
        if (after === q) after = [2 * q[0] - p[0], 2 * q[1] - p[1], 2 * q[2] - p[2]];
        var s = i / (points.length - 1), t = (i + 1) / (points.length - 1);
        [[p, q, 1, s], [p, q, -1, s], [q, after, 1, t], [q, after, 1, t], [p, q, -1, s], [q, after, -1, t]].forEach(function (v) {
          out.push(v[0][0], v[0][1], v[0][2], v[1][0], v[1][1], v[1][2], v[2], v[3]);
        });
      }
      return mesh(gl, line, out, [["at", 3], ["next", 3], ["side", 2]]);
    }
    var arcs = [];
    skills.forEach(function (s) {
      s.pin = ribbon([[s.x, s.top, s.z], [s.x, s.top + 0.5, s.z]]);
      s.links.forEach(function (id) {
        var to = byId[id], points = [], gap = sub(to.bird, s.bird), rise = 0.35 + 0.26 * Math.sqrt(dot(gap, gap));
        for (var i = 0; i <= 28; i++) {
          var t = i / 28, at = mix3(s.bird, to.bird, t);
          at[1] += rise * 4 * t * (1 - t);
          points.push(at);
        }
        arcs.push({ from: s, to: to, draw: ribbon(points) });
      });
    });

    // Labels over the map
    var groupLabels = Array.prototype.slice.call(names.querySelectorAll("button"));
    groupLabels.forEach(function (label, i) {
      label.addEventListener("click", function () { look(focus === i ? -1 : i); });
    });
    skills.forEach(function (s) {
      s.label = document.createElement("span");
      s.label.textContent = s.id;
      s.label.setAttribute("aria-hidden", "true");
      s.label.hidden = true;
      names.appendChild(s.label);
    });

    function narrow() { return stage.width < 640; }
    function frameAll() {
      if (focus >= 0) return;
      var aspect = stage.width / stage.height;
      goal.far = Math.max(21, narrow() ? 23 / aspect : 35 / aspect);
      goal.at = narrow() ? [1.8, 0, 0] : [0, 0, 1.7];
      if (!touched) goal.yaw = narrow() ? 1.35 : 0;
      if (!view) { cam.far = goal.far * 1.5; cam.pitch = 1.25; cam.yaw = goal.yaw - 0.7; cam.at = goal.at; }
    }
    function look(i) {
      focus = i;
      groupLabels.forEach(function (label, n) { label.setAttribute("aria-pressed", String(n === i)); });
      if (i < 0) frameAll();
      else { goal.at = [ISLANDS[i][0], 0.7, ISLANDS[i][1]]; goal.far = narrow() ? 15 : 13; }
      goal.pitch = i < 0 ? 0.82 : 1;
      stage.wake();
    }

    var panel = root.querySelector(".map-panel");
    function buttons(ids) {
      var box = document.createElement("p");
      ids.forEach(function (id) {
        var button = document.createElement("button");
        button.type = "button";
        button.textContent = id;
        button.addEventListener("click", function () {
          choose(byId[id]);
          panel.querySelector("a").focus();
        });
        box.appendChild(button);
      });
      return box;
    }
    function choose(skill) {
      chosen = skill;
      var link = panel.querySelector("a");
      link.textContent = skill.id;
      link.href = "/skills/" + skill.id;
      panel.querySelector("[data-text]").textContent = skill.text;
      [["to", skill.links], ["from", skill.from]].forEach(function (row) {
        var box = panel.querySelector('[data-links="' + row[0] + '"]');
        box.hidden = !row[1].length;
        box.replaceChild(buttons(row[1]), box.lastElementChild);
      });
      if (focus >= 0 && focus !== skill.group) look(skill.group);
      stage.wake();
    }

    function camera() {
      var c = Math.cos(cam.pitch), e = [
        cam.at[0] + Math.sin(cam.yaw) * c * cam.far, cam.at[1] + Math.sin(cam.pitch) * cam.far,
        cam.at[2] + Math.cos(cam.yaw) * c * cam.far
      ];
      var back = unit(sub(e, cam.at)), right = unit(cross([0, 1, 0], back)), up = cross(back, right);
      var f = 1 / Math.tan(0.3), near = 1, far = 90, flat = stage.height / stage.width;
      eye = back;
      return times(
        [f * flat, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0],
        [right[0], up[0], back[0], 0, right[1], up[1], back[1], 0, right[2], up[2], back[2], 0, -dot(right, e), -dot(up, e), -dot(back, e), 1]
      );
    }
    function project(p) {
      var w = view[3] * p[0] + view[7] * p[1] + view[11] * p[2] + view[15];
      return [
        ((view[0] * p[0] + view[4] * p[1] + view[8] * p[2] + view[12]) / w + 1) * stage.width / 2,
        (1 - (view[1] * p[0] + view[5] * p[1] + view[9] * p[2] + view[13]) / w) * stage.height / 2
      ];
    }
    /** The edge of an island that faces the reader. */
    function shore(i) {
      var reach = 1 + 0.84 * Math.sqrt(skills.filter(function (s) { return s.group === i; }).length - 1);
      return [ISLANDS[i][0] + Math.sin(cam.yaw) * reach, 0, ISLANDS[i][1] + Math.cos(cam.yaw) * reach];
    }
    function put(label, at, drop) {
      var half = label.offsetWidth / 2, x = Math.max(half, Math.min(stage.width - half, at[0]));
      label.style.transform = "translate(" + x.toFixed(1) + "px," + (at[1] + drop).toFixed(1) + "px) translate(-50%,-50%)";
    }

    function draw(step) {
      if (!stage.width) return;
      clock += step;
      var ease = moving() ? 1 - Math.exp(-step * 3.2) : 1, sway = moving() && !touched ? Math.sin(clock * 0.16) * 0.28 : 0;
      cam.yaw = mix(cam.yaw, goal.yaw + sway, ease);
      cam.pitch = mix(cam.pitch, goal.pitch, ease);
      cam.far = mix(cam.far, goal.far, ease);
      cam.at = mix3(cam.at, goal.at, ease);
      view = camera();
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

      gl.useProgram(land.id);
      gl.uniformMatrix4fv(land.at("view"), false, view);
      gl.uniform3fv(land.at("light"), light);
      ground();

      gl.useProgram(solid.id);
      gl.uniformMatrix4fv(solid.at("view"), false, view);
      gl.uniform3fv(solid.at("light"), light);
      gl.uniform3fv(solid.at("eye"), eye);
      gl.uniform3fv(solid.at("haze"), rgb("#2b1237"));
      skills.forEach(function (s) {
        var main = s === chosen || s === hover, near = chosen && (chosen.links.indexOf(s.id) >= 0 || chosen.from.indexOf(s.id) >= 0);
        s.lift = mix(s.lift, main ? 1 : 0, ease);
        var spin = clock * 0.5 + s.beat, ring = main ? 0.16 : 0.07;
        var at = [s.bird[0] + Math.cos(spin) * ring, s.bird[1] + s.lift * 0.18 + 0.05 * Math.sin(clock * 1.7 + s.beat), s.bird[2] + Math.sin(spin) * ring];
        gl.uniform1f(solid.at("flap"), 0.15 + (main ? 0.45 : 0.22) * Math.sin(clock * (main ? 9 : 5) + s.beat));
        gl.uniform3fv(solid.at("color"), main ? white : s.core ? sun : coral);
        gl.uniform1f(solid.at("fade"), main || near || (focus >= 0 && s.group === focus) ? 0 : 0.18);
        gl.uniformMatrix4fv(solid.at("model"), false, pose(at, [-Math.sin(spin), 0, Math.cos(spin)], [0, 1, 0], 0.15, 0.3 * (1 + 0.6 * s.lift)));
        body();
      });

      gl.enable(gl.BLEND);
      gl.depthMask(false);
      gl.useProgram(line.id);
      gl.uniformMatrix4fv(line.at("view"), false, view);
      gl.uniform2f(line.at("size"), stage.width, stage.height);
      gl.uniform1f(line.at("clock"), -1);
      gl.uniform1f(line.at("width"), 1.2);
      gl.uniform4f(line.at("color"), 1, 1, 1, 0.5);
      skills.forEach(function (s) { s.pin(); });
      arcs.forEach(function (arc) {
        var lit = arc.from === chosen || arc.to === chosen;
        gl.uniform1f(line.at("width"), lit ? 2.6 : 1.3);
        gl.uniform1f(line.at("clock"), lit && moving() ? clock * 0.45 + 50 : -1);
        if (lit) gl.uniform4f(line.at("color"), 1, 0.76, 0.1, 0.85);
        else gl.uniform4f(line.at("color"), 0.87, 0.75, 0.95, 0.3);
        arc.draw();
      });
      gl.depthMask(true);
      gl.disable(gl.BLEND);

      groupLabels.forEach(function (label, i) { 
        label.hidden = focus >= 0 && focus !== i;
        put(label, project(shore(i)), 6);
      });
      skills.forEach(function (s) {
        s.screen = project(s.bird);
        var show = s === chosen || s === hover || s.group === focus;
        if (s.label.hidden === show) s.label.hidden = !show;
        if (show) { s.label.className = s === chosen ? "on" : ""; put(s.label, s.screen, -24); }
      });
    }

    // Drag to turn, click a bird to choose it. Vertical swipes still scroll the page.
    var drag = null;
    function nearest(event) {
      var box = canvas.getBoundingClientRect(), x = event.clientX - box.left, y = event.clientY - box.top, best = null, least = 34;
      skills.forEach(function (s) {
        if (!s.screen) return;
        var d = Math.hypot(s.screen[0] - x, s.screen[1] - y);
        if (d < least) { least = d; best = s; }
      });
      return best;
    }
    canvas.addEventListener("pointerdown", function (event) {
      drag = { x: event.clientX, y: event.clientY, yaw: goal.yaw, pitch: goal.pitch, moved: false };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", function (event) {
      if (!drag) {
        var over = nearest(event);
        if (over !== hover) { hover = over; canvas.style.cursor = over ? "pointer" : ""; stage.wake(); }
        return;
      }
      var dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 6) return;
      if (!drag.moved) { drag.moved = true; if (!touched) { touched = true; drag.yaw = cam.yaw; } }
      goal.yaw = drag.yaw - dx * 0.007;
      goal.pitch = Math.max(0.3, Math.min(1.45, drag.pitch + dy * 0.005));
      stage.wake();
    });
    canvas.addEventListener("pointerup", function (event) {
      var hit = drag && !drag.moved && nearest(event);
      drag = null;
      if (hit) choose(hit);
    });
    canvas.addEventListener("pointercancel", function () { drag = null; });
    canvas.addEventListener("pointerleave", function () { hover = null; stage.wake(); });
    root.querySelectorAll("[data-move]").forEach(function (button) {
      button.addEventListener("click", function () {
        var move = button.getAttribute("data-move");
        if (move === "all") { touched = false; goal.pitch = 0.82; look(-1); return; }
        if (move === "in" || move === "out") goal.far = Math.max(7, Math.min(48, goal.far * (move === "in" ? 0.78 : 1.28)));
        else { if (!touched) { touched = true; goal.yaw = cam.yaw; } goal.yaw += move === "left" ? -0.5 : 0.5; }
        stage.wake();
      });
    });

    function fromAddress() {
      var asked = byId[window.location.hash.slice(1)];
      if (asked) { choose(asked); look(asked.group); }
      return asked;
    }
    if (!fromAddress()) choose(byId[root.getAttribute("data-first")]);
    window.addEventListener("hashchange", fromAddress);
    stage.start();
  }

  function setupPause() {
    var buttons = document.querySelectorAll("[data-motion]");
    function apply() {
      buttons.forEach(function (button) {
        button.hidden = still.matches;
        button.textContent = paused ? "Play motion" : "Pause motion";
      });
      document.documentElement.classList.toggle("paused", paused);
      scenes.forEach(function (one) { one.wake(); });
    }
    buttons.forEach(function (button) {
      button.addEventListener("click", function () { paused = !paused; apply(); });
    });
    still.addEventListener("change", apply);
    apply();
  }

  function init() {
    try { setupFlock(); } catch (error) { document.documentElement.classList.remove("flying"); }
    setupMap();
    setupPause();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
