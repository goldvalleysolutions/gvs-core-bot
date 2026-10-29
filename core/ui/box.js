/* Tabs, password reveal, mobile nav, provider→model dropdowns. No network. */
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

  function fillModels() {
    var data = catalog();
    var provider = document.getElementById("provider");
    var preset = document.getElementById("preset");
    var model = document.getElementById("model");
    if (!data || !provider || !model || model.tagName !== "SELECT") return;
    var wrap = document.getElementById("preset-wrap");
    var keyWrap = document.getElementById("api-key-wrap");
    var presetVal = preset ? preset.value : "openrouter";
    if (wrap) wrap.hidden = provider.value !== "openai_compat";
    if (keyWrap) keyWrap.hidden = provider.value === "stub";
    var current = model.value;
    var options = listFor(data, provider.value, presetVal);
    model.innerHTML = "";
    options.forEach(function (pair) {
      var opt = document.createElement("option");
      opt.value = pair[0];
      opt.textContent = pair[1];
      if (pair[0] === current) opt.selected = true;
      model.appendChild(opt);
    });
    if (current && !options.some(function (pair) { return pair[0] === current; })) {
      var extra = document.createElement("option");
      extra.value = current;
      extra.textContent = current;
      extra.selected = true;
      model.appendChild(extra);
    }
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
