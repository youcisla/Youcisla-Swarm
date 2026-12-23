/* Youcisla Swarm - finds the skills for a request, with the runtime's word matching.
   Everything runs in the page: what you type is not sent anywhere. */
(function () {
  "use strict";

  var data = window.YS_FINDER;

  function stem(word) {
    for (var i = 0; i < data.ends.length; i++) {
      var end = data.ends[i];
      if (word.length - end.length >= 3 && word.slice(-end.length) === end) {
        word = word.slice(0, -end.length) + (end === "ied" || end === "ies" ? "y" : "");
        break;
      }
    }
    var last = word.slice(-1);
    if (word.length > 3 && last === word.slice(-2, -1) && "aeiouls".indexOf(last) < 0) word = word.slice(0, -1);
    return word;
  }

  /** Skills for a request, best first. Empty when no skill fits well. */
  function rank(request) {
    var words = {}, scores = {}, known = 0, total = 0;
    (request.toLowerCase().replace(/['\u2019]/g, "").match(/[a-z0-9]+/g) || []).forEach(function (word) {
      if (word.length > 1 && data.skip.indexOf(word) < 0) words[stem(word)] = true;
    });
    Object.keys(words).forEach(function (word) {
      var row = Object.prototype.hasOwnProperty.call(data.words, word) ? data.words[word] : [];
      total++;
      if (row.length) known++;
      for (var i = 0; i < row.length; i += 2) scores[row[i]] = (scores[row[i]] || 0) + row[i + 1];
    });
    var order = Object.keys(scores).sort(function (a, b) { return scores[b] - scores[a] || a - b; });
    if (!order.length || scores[order[0]] < 0.8 || known / total < 0.34) return [];
    return order.filter(function (n) { return scores[n] >= scores[order[0]] * 0.45; }).slice(0, 4).map(function (n) {
      return data.skills[n];
    });
  }
  window.findSkills = rank;

  function init() {
    var form = document.getElementById("finder");
    if (!form || !data) return;
    var ask = document.getElementById("ask"), list = document.getElementById("matches");
    var found = document.getElementById("found"), reader = document.getElementById("reader");
    var body = form.querySelector(".finder-body"), shown = null, timer = 0;

    function show(skill) {
      if (shown === skill.id) return;
      shown = skill.id;
      reader.innerHTML = skill.html; // built and escaped by scripts/site_home.py
      reader.classList.remove("fresh");
      void reader.offsetWidth; // restarts the short entrance
      reader.classList.add("fresh");
      list.querySelectorAll("a").forEach(function (link) {
        if (link.dataset.id === skill.id) link.setAttribute("aria-current", "true");
        else link.removeAttribute("aria-current");
      });
    }
    function update() {
      var skills = rank(ask.value);
      form.querySelectorAll("[data-ask]").forEach(function (chip) {
        chip.setAttribute("aria-pressed", String(chip.textContent === ask.value));
      });
      body.classList.toggle("none", !skills.length);
      found.textContent = skills.length ? "Skills that fit"
        : ask.value.trim() ? "No skill fits this well. Your assistant works as usual." : "Describe a task to see its skills.";
      list.textContent = "";
      skills.forEach(function (skill) {
        var item = document.createElement("li"), link = document.createElement("a");
        var name = document.createElement("b"), text = document.createElement("span");
        link.href = "/skills/" + skill.id;
        link.dataset.id = skill.id;
        name.textContent = skill.id;
        text.textContent = skill.text;
        link.append(name, text);
        link.addEventListener("click", function (event) {
          // On a phone the summary is below the list, so the link opens the page.
          if (event.ctrlKey || event.metaKey || event.shiftKey || shown === skill.id || window.innerWidth < 860) return;
          event.preventDefault();
          show(skill);
        });
        item.appendChild(link);
        list.appendChild(item);
      });
      shown = null;
      if (skills.length) show(skills[0]);
    }
    ask.addEventListener("input", function () {
      window.clearTimeout(timer);
      timer = window.setTimeout(update, 120);
    });
    form.addEventListener("submit", function (event) { event.preventDefault(); update(); });
    form.querySelectorAll("[data-ask]").forEach(function (chip) {
      chip.addEventListener("click", function () { ask.value = chip.textContent; update(); });
    });
    update();
  }
  if (typeof document === "undefined") return;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
