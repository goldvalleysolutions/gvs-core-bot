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

  function suggested() {
    var data = catalog();
    var provider = document.getElementById("provider");
    if (!data || !provider) return [];
    return data[provider.value] || [];
  }

  function setOptions(list, ids) {
    list.innerHTML = "";
    ids.forEach(function (id) {
      var opt = document.createElement("option");
      opt.value = id;
      list.appendChild(opt);
    });
  }

  function fillModels(event) {
    var provider = document.getElementById("provider");
    var model = document.getElementById("model");
    var list = document.getElementById("model-options");
    if (!provider || !model || !list) return;
    var keyWrap = document.getElementById("api-key-wrap");
    var load = document.getElementById("load-models");
    if (keyWrap) keyWrap.hidden = provider.value === "stub";
    if (load) load.hidden = provider.value !== "openrouter";
    var ids = suggested();
    setOptions(list, ids);
    // A provider switch makes the old id meaningless; offer the first suggestion instead.
    if (event && ids.length && ids.indexOf(model.value) < 0) model.value = ids[0];
  }

  /* Save stays disabled until Test model passes for the current provider + model + key.
     The server enforces the same rule with the returned token. */
  function bindModelGate() {
    var gate = document.querySelector("[data-model-gate]");
    if (!gate) return;
    var form = gate.closest("form");
    var save = document.getElementById("save-model");
    var test = document.getElementById("test-model");
    var token = document.getElementById("model_token");
    var status = document.getElementById("model-status");
    var provider = document.getElementById("provider");
    if (!form || !save || !test || !token || !provider) return;
    var savedOk = gate.hasAttribute("data-saved-ok");

    function setSave(on) {
      save.disabled = !on;
      save.setAttribute("aria-disabled", on ? "false" : "true");
    }
    function say(text, kind) {
      if (!status) return;
      status.textContent = text;
      status.className = "model-status" + (kind ? " " + kind : "");
    }
    function changed() {
      token.value = "";
      savedOk = false;
      setSave(provider.value === "stub");
      say(provider.value === "stub" ? "" : "Settings changed. Test the model to unlock Save.", "");
    }
    ["provider", "model", "api_key"].forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      el.addEventListener("input", changed);
      el.addEventListener("change", changed);
    });
    if (!savedOk) setSave(provider.value === "stub" || !!token.value);

    test.addEventListener("click", function (e) {
      if (!window.fetch) return; // no fetch: the button posts the form (server fallback)
      e.preventDefault();
      var body = new URLSearchParams(new FormData(form));
      body.set("action", "test");
      test.disabled = true;
      say("Testing the model…", "busy");
      fetch(gate.getAttribute("data-test-url"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
        body: body.toString()
      })
        .then(function (resp) { return resp.json(); })
        .then(function (data) {
          token.value = data.ok ? data.token || "" : "";
          setSave(!!data.ok);
          say(data.message || (data.ok ? "The model answered." : "The test failed."), data.ok ? "ok" : "error");
        })
        .catch(function () {
          token.value = "";
          setSave(false);
          say("Could not run the test. Check the connection and try again.", "error");
        })
        .then(function () { test.disabled = false; });
    });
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

  function row(tplId, text) {
    var tpl = document.getElementById(tplId);
    if (!tpl) return null;
    var li = tpl.content.firstElementChild.cloneNode(true);
    var bubble = li.querySelector(".bubble");
    if (bubble && text !== null) bubble.appendChild(document.createTextNode(text));
    return li;
  }

  /* Live activity steps (SSE over fetch). Labels and details come from tool metadata on
     the server; raw arguments and results are never sent. */
  function readEvents(stream, onEvent) {
    var reader = stream.getReader();
    var decoder = new TextDecoder();
    var buffer = "";
    var gotReply = false;
    function pump() {
      return reader.read().then(function (chunk) {
        if (chunk.done) return gotReply;
        buffer += decoder.decode(chunk.value, { stream: true });
        var frames = buffer.split("\n\n");
        buffer = frames.pop();
        frames.forEach(function (frame) {
          var name = "message";
          var data = "";
          frame.split("\n").forEach(function (line) {
            if (line.indexOf("event: ") === 0) name = line.slice(7);
            else if (line.indexOf("data: ") === 0) data += line.slice(6);
          });
          if (!data) return;
          try {
            var parsed = JSON.parse(data);
            if (name === "reply") gotReply = true;
            onEvent(name, parsed);
          } catch (err) { /* ignore a malformed frame */ }
        });
        return pump();
      });
    }
    return pump();
  }

  function showStep(thinking, step) {
    var label = thinking.querySelector(".thinking-label");
    var list = thinking.querySelector(".activity");
    if (!list) return;
    if (step.type === "thinking") {
      if (label) label.textContent = (step.label || "Thinking") + "…";
      return;
    }
    var key = (step.label || "") + "|" + (step.detail || "");
    var item = null;
    [].forEach.call(list.children, function (li) {
      if (li.getAttribute("data-key") === key && li.getAttribute("data-status") === "running") item = li;
    });
    if (!item) {
      item = document.createElement("li");
      item.setAttribute("data-key", key);
      item.className = "step " + (step.kind === "read" ? "lookup" : "action");
      var what = document.createElement("span");
      what.className = "step-label";
      what.textContent = step.label || "Working";
      item.appendChild(what);
      if (step.detail) {
        var detail = document.createElement("span");
        detail.className = "step-detail";
        detail.textContent = " · " + step.detail;
        item.appendChild(detail);
      }
      list.appendChild(item);
    }
    item.setAttribute("data-status", step.status || "running");
    if (label && step.status === "running") label.textContent = (step.label || "Working") + "…";
  }

  function stepsToggle(steps) {
    var box = document.createElement("details");
    box.className = "steps";
    var summary = document.createElement("summary");
    summary.textContent = "Show steps (" + steps.length + ")";
    box.appendChild(summary);
    var list = document.createElement("ol");
    list.className = "activity";
    [].forEach.call(steps, function (li) { list.appendChild(li.cloneNode(true)); });
    box.appendChild(list);
    box.addEventListener("toggle", function () {
      summary.textContent = (box.open ? "Hide steps (" : "Show steps (") + steps.length + ")";
    });
    return box;
  }

  function bindChat() {
    var form = document.getElementById("chat-form");
    var input = document.getElementById("text");
    var log = document.getElementById("chat-log");
    var send = document.getElementById("chat-send");
    if (!form || !input || !log || !window.fetch) return;
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        if (form.requestSubmit) form.requestSubmit(); else form.dispatchEvent(new Event("submit"));
      }
    });
    form.addEventListener("submit", function (e) {
      var text = input.value.trim();
      e.preventDefault();
      if (!text) return;
      var empty = document.querySelector(".chat-empty");
      if (empty) empty.remove();
      log.appendChild(row("tpl-you", text));
      var thinking = row("tpl-thinking", null);
      log.appendChild(thinking);
      thinking.scrollIntoView({ block: "end" });
      input.value = "";
      send.disabled = true;
      var finish = function (data) {
        var li = row("tpl-bot", data.text || "");
        if (data.error) { li.classList.add("error"); li.setAttribute("role", "alert"); }
        var steps = thinking.querySelectorAll(".activity li");
        if (steps.length) li.appendChild(stepsToggle(steps));
        thinking.replaceWith(li);
      };
      var fail = function () {
        finish({ text: "The message didn't send. Check your connection and try again.", error: "network" });
      };
      var url = form.getAttribute("action") || window.location.pathname;
      var body = new URLSearchParams({ text: text }).toString();
      var canStream = !!(window.ReadableStream && window.TextDecoder);
      fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
          Accept: canStream ? "text/event-stream" : "application/json"
        },
        body: body
      })
        .then(function (resp) {
          if (!resp.ok) throw new Error("HTTP " + resp.status);
          var type = resp.headers.get("content-type") || "";
          if (!canStream || type.indexOf("text/event-stream") < 0 || !resp.body) {
            return resp.json().then(finish);
          }
          return readEvents(resp.body, function (name, data) {
            if (name === "step") showStep(thinking, data);
            if (name === "reply") finish(data);
          }).then(function (gotReply) { if (!gotReply) fail(); });
        })
        .catch(fail)
        .then(function () {
          send.disabled = false;
          input.focus();
          log.lastElementChild.scrollIntoView({ block: "end" });
        });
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
        var what = btn.getAttribute("data-toggle-label") || "password";
        btn.setAttribute("aria-label", (show ? "Hide " : "Show ") + what);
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
    bindModelGate();
    bindChat();
    var provider = document.getElementById("provider");
    if (provider) provider.addEventListener("change", fillModels);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
