/* Tabs + provider→model dropdowns. No network; catalog is inlined as JSON. */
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
    var tabs = document.querySelectorAll("[role=tab][data-tab]");
    if (!tabs.length) return;
    tabs.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = btn.getAttribute("data-tab");
        tabs.forEach(function (other) {
          other.setAttribute("aria-selected", other === btn ? "true" : "false");
        });
        document.querySelectorAll("[role=tabpanel]").forEach(function (panel) {
          panel.hidden = panel.id !== "panel-" + id;
        });
      });
    });
  }

  function init() {
    bindTabs();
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
