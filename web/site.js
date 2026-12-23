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

  // Parts marked data-enter move into place once, when the reader reaches them.
  function setupEnter() {
    if (!window.IntersectionObserver || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var watch = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.remove("waiting");
        watch.unobserve(entry.target);
      });
    }, { threshold: 0.2 });
    document.querySelectorAll("[data-enter]").forEach(function (part) {
      if (part.getBoundingClientRect().top < window.innerHeight) return;
      part.classList.add("waiting");
      watch.observe(part);
    });
  }

  function init() {
    setupNav();
    setupMetrics();
    setupCopy();
    setupCatalog();
    setupTools();
    setupEnter();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
