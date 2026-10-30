/* Tabs, password reveal, mobile nav, provider→model suggestions. Network only for
   the optional same-origin "Load models" button (/setup/models). */
(function () {
  function catalog() {
    var node = document.getElementById("model-catalog");
    if (!node) return null;
    try {
      return JSON.parse(node.textContent || "{}");
    } catch (err) {
      return null;
    }
  }

  function listFor(data, provider, preset) {
    var block = data[provider] || {};
    if (block[preset]) return block[preset];
    if (block[""]) return block[""];
    if (block.models) return block.models;
    return [];
  }

  function setOptions(list, ids) {
    list.innerHTML = "";
    ids.forEach(function (id) {
      var opt = document.createElement("option");
      opt.value = id;
      list.appendChild(opt);
    });
  }

  function suggested() {
    var data = catalog();
    var provider = document.getElementById("provider");
    var preset = document.getElementById("preset");
    if (!data || !provider) return [];
    var presetVal = preset ? preset.value : "openrouter";
    return listFor(data, provider.value, presetVal).map(function (pair) { return pair[0]; });
  }

  function fillModels(event) {
    var provider = document.getElementById("provider");
    var preset = document.getElementById("preset");
    var model = document.getElementById("model");
    var list = document.getElementById("model-options");
    if (!provider || !model || !list) return;
    var wrap = document.getElementById("preset-wrap");
    var keyWrap = document.getElementById("api-key-wrap");
    var load = document.getElementById("load-models");
    var presetVal = preset ? preset.value : "openrouter";
    if (wrap) wrap.hidden = provider.value !== "openai_compat";
    if (keyWrap) keyWrap.hidden = provider.value === "stub";
    if (load) load.hidden = !(provider.value === "openai_compat" && presetVal === "openrouter");
    var ids = suggested();
    setOptions(list, ids);
    // A provider switch makes the old id meaningless; offer the first suggestion instead.
    if (event && ids.length && ids.indexOf(model.value) < 0) model.value = ids[0];
  }

  function bindLoadModels() {
    var load = document.getElementById("load-models");
    var list = document.getElementById("model-options");
    var hint = document.getElementById("model-hint");
    if (!load || !list || !window.fetch) return;
    load.addEventListener("click", function () {
      var keep = suggested();
      load.disabled = true;
      if (hint) hint.textContent = "Loading OpenRouter models…";
      fetch("/setup/models", { credentials: "same-origin" })
        .then(function (resp) { return resp.ok ? resp.json() : { models: [] }; })
        .then(function (body) {
          var ids = (body && body.models) || [];
          if (!ids.length) throw new Error("empty");
          setOptions(list, keep.concat(ids.filter(function (id) { return keep.indexOf(id) < 0; })));
          if (hint) hint.textContent = ids.length + " OpenRouter models loaded. Start typing to filter.";
        })
        .catch(function () {
          setOptions(list, keep);
          if (hint) hint.textContent = "Could not load the list. Type a model id or pick a suggestion.";
        })
        .then(function () { load.disabled = false; });
    });
  }

  function bindTabs() {
    var list = document.querySelector("[role=tablist]");
    if (!list) return;
    var tabs = [].slice.call(list.querySelectorAll("[role=tab][data-tab]"));
    if (!tabs.length) return;

    function select(btn, focus) {
      tabs.forEach(function (other) {
        var on = other === btn;
        other.setAttribute("aria-selected", on ? "true" : "false");
        other.tabIndex = on ? 0 : -1;
      });
      document.querySelectorAll("[role=tabpanel]").forEach(function (panel) {
        var id = btn.getAttribute("aria-controls") || "panel-" + btn.getAttribute("data-tab");
        panel.hidden = panel.id !== id;
      });
      if (focus) btn.focus();
    }

    tabs.forEach(function (btn, i) {
      var on = btn.getAttribute("aria-selected") === "true";
      btn.tabIndex = on ? 0 : -1;
      btn.addEventListener("click", function () { select(btn, false); });
      btn.addEventListener("keydown", function (e) {
        var next = i;
        if (e.key === "ArrowRight") next = (i + 1) % tabs.length;
        else if (e.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = tabs.length - 1;
        else return;
        e.preventDefault();
        select(tabs[next], true);
      });
    });

    var want = "";
    try {
      want = new URLSearchParams(location.search).get("tab") || "";
    } catch (err) {
      want = "";
    }
    if (!want) want = (location.hash || "").replace(/^#/, "");
    if (want) {
      var match = tabs.filter(function (t) {
        return t.getAttribute("data-tab") === want;
      })[0];
      if (match) select(match, false);
    }
  }

  function bindPasswordToggle() {
    document.querySelectorAll("[data-password-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = document.getElementById(btn.getAttribute("data-password-toggle"));
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.setAttribute("aria-pressed", show ? "true" : "false");
        btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });
  }

  function bindNav() {
    var toggle = document.getElementById("navToggle");
    var menu = document.getElementById("mobileMenu");
    if (!toggle || !menu) return;
    function setOpen(open) {
      menu.classList.toggle("hidden", !open);
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    }
    toggle.addEventListener("click", function () {
      setOpen(menu.classList.contains("hidden"));
    });
    menu.addEventListener("click", function (e) {
      if (e.target.closest("a")) setOpen(false);
    });
    if (window.matchMedia) {
      var mq = window.matchMedia("(min-width: 768px)");
      var close = function (e) {
        if (e.matches) setOpen(false);
      };
      if (mq.addEventListener) mq.addEventListener("change", close);
      else if (mq.addListener) mq.addListener(close);
    }
  }

  function init() {
    bindTabs();
    bindPasswordToggle();
    bindNav();
    bindLoadModels();
    var provider = document.getElementById("provider");
    var preset = document.getElementById("preset");
    if (provider) provider.addEventListener("change", fillModels);
    if (preset) preset.addEventListener("change", fillModels);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
