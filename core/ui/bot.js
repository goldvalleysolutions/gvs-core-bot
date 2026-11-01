/* Tabs (+ Advanced gating), password reveal, mobile nav, per-provider model lists,
   dialogs and copy buttons. Network: same-origin only (model lists, saved-key reveal,
   Advanced setting, Test model, chat). */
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

  function retiring() {
    var node = document.getElementById("model-retiring");
    if (!node) return {};
    try {
      return JSON.parse(node.textContent || "{}") || {};
    } catch (err) {
      return {};
    }
  }

  function modelLabel(id) {
    var date = retiring()[id];
    return date ? id + " (retires " + date + ")" : id;
  }

  function replacements() {
    var node = document.getElementById("model-replacements");
    if (!node) return {};
    try {
      return JSON.parse(node.textContent || "{}") || {};
    } catch (err) {
      return {};
    }
  }

  /* Full retirement date under the picker: a narrow closed select truncates the label. */
  function showRetiring(id) {
    var node = document.getElementById("model-retiring-hint");
    if (!node) return;
    var date = retiring()[id];
    var text = "";
    if (date) {
      text = "This model retires on " + date + ".";
      var swap = replacements()[id];
      if (swap) text += " Consider " + swap + ".";
    }
    node.textContent = text;
    node.hidden = !text;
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
      opt.label = modelLabel(id);
      list.appendChild(opt);
    });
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

  /* Switching provider loads THAT provider's model list from its free list-models
     endpoint (via the server, which holds any saved key). Lists are kept per provider
     (and per typed key) for this page; on failure the curated suggestions stay and any
     id can be typed. */
  function bindModelPicker() {
    var picker = document.querySelector("[data-models-url]");
    var provider = document.getElementById("provider");
    var model = document.getElementById("model");
    var pick = document.getElementById("model-pick");
    var list = document.getElementById("model-options");
    var hint = document.getElementById("model-hint");
    var key = document.getElementById("api_key");
    if (!picker || !provider || !model || !pick || !list) return;
    var url = picker.getAttribute("data-models-url");
    model.addEventListener("input", function () { showRetiring(model.value); });
    model.addEventListener("change", function () { showRetiring(model.value); });
    var form = provider.closest("form");
    var cache = {};
    var seq = 0;

    function fill(ids, keepModel) {
      var current = model.value;
      // Blank model: the provider's recommended (first suggested) id, as the server uses.
      if (!current && ids.length) {
        var rec = suggested()[0];
        current = rec || ids[0];
      }
      if (!keepModel && ids.length && ids.indexOf(current) < 0) current = ids[0];
      var all = ids.indexOf(current) < 0 && current ? [current].concat(ids) : ids;
      setOptions(list, all);
      pick.innerHTML = "";
      all.forEach(function (id) {
        var opt = document.createElement("option");
        opt.value = id;
        opt.textContent = modelLabel(id);
        if (id === current) opt.selected = true;
        pick.appendChild(opt);
      });
      if (model.value !== current) {
        model.value = current;
        model.dispatchEvent(new Event("change"));
      }
      showRetiring(model.value);
    }
    function say(text) { if (hint) hint.textContent = text; }
    function load(keepModel) {
      var peer = provider.value;
      var keyWrap = document.getElementById("api-key-wrap");
      if (keyWrap) keyWrap.hidden = peer === "stub";
      document.querySelectorAll("[data-env-key-hint]").forEach(function (el) {
        el.hidden = el.getAttribute("data-env-key-hint") !== peer;
      });
      fill(suggested(), keepModel);
      if (peer === "stub" || !url || !window.fetch || !form) { say(""); return; }
      var typed = key && key.value ? "typed:" + key.value.length : "saved";
      var slot = peer + "|" + typed;
      if (cache[slot]) { fill(cache[slot].models, true); say(cache[slot].message); return; }
      var mine = ++seq;
      say("Loading models from the provider…");
      var body = new URLSearchParams();
      var csrf = form.querySelector("input[name=csrf]");
      if (csrf) body.set("csrf", csrf.value);
      body.set("provider", peer);
      if (key && key.value) body.set("api_key", key.value);
      fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
        body: body.toString()
      })
        .then(function (resp) { return resp.json(); })
        .then(function (data) {
          if (mine !== seq || provider.value !== peer) return;
          var ids = (data && data.models) || [];
          if (data && data.source === "provider") cache[slot] = data;
          if (ids.length) fill(ids, true);
          say((data && data.message) || "Pick a suggestion or type any model id.");
        })
        .catch(function () {
          if (mine !== seq) return;
          say("Could not load the list. Pick a suggestion or type any model id.");
        });
    }
    provider.addEventListener("change", function () {
      // A key belongs to one provider: never send it to the next one's list endpoint.
      // This also drops a saved key revealed with the eye, so it is never "typed" here.
      if (key && key.value) key.value = "";
      savedKeyLook(provider.value);
      load(false);
    });
    pick.addEventListener("change", function () {
      model.value = pick.value;
      model.dispatchEvent(new Event("input"));
      showRetiring(model.value);
    });
    /* The saved-key look (******, hint, eye reveal) only for the provider it was saved for. */
    function savedKeyLook(peer) {
      if (!key || !key.hasAttribute("data-key-for")) return;
      var here = key.getAttribute("data-key-for") === peer;
      key.placeholder = here ? "******" : "";
      if (here) key.setAttribute("data-reveal-url", key.getAttribute("data-reveal-base") + "?provider=" + encodeURIComponent(peer));
      else key.removeAttribute("data-reveal-url");
      if (key.type === "text") {
        key.type = "password";
        var eye = document.querySelector("[data-password-toggle=api_key]");
        if (eye) { eye.setAttribute("aria-pressed", "false"); eye.setAttribute("aria-label", "Show key"); }
      }
      var p = key.closest("p");
      var note = p && p.querySelector("small.hint");
      if (note) note.textContent = key.getAttribute(here ? "data-hint-saved" : "data-hint-new") || "";
    }
    if (key) key.addEventListener("change", function () { load(true); });
    load(true);
  }

  /* Saved key: shown as ****** until the eye is clicked, then fetched once from the
     admin-only endpoint. Never written anywhere else. */
  function revealSaved(input, done) {
    var url = input.getAttribute("data-reveal-url");
    if (!url || input.value || !window.fetch) { done(); return; }
    fetch(url, { credentials: "same-origin", cache: "no-store" })
      .then(function (resp) { return resp.ok ? resp.json() : { key: "" }; })
      .then(function (data) { if (data && data.key) input.value = data.key; })
      .catch(function () {})
      .then(done);
  }

  function bindDialogs() {
    document.querySelectorAll("[data-dialog-open]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var dlg = document.getElementById(btn.getAttribute("data-dialog-open"));
        if (dlg && dlg.showModal) dlg.showModal();
      });
    });
    document.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var dlg = btn.closest("dialog");
        if (dlg) dlg.close();
      });
    });
    document.querySelectorAll("dialog[data-autoshow]").forEach(function (dlg) {
      if (!dlg.showModal) return;
      dlg.close();
      dlg.showModal();
    });
  }

  function bindCopy() {
    document.querySelectorAll("[data-copy]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var src = document.getElementById(btn.getAttribute("data-copy"));
        if (!src) return;
        var text = src.textContent || "";
        var ok = function () {
          btn.textContent = "Copied";
          setTimeout(function () { btn.textContent = "Copy"; }, 1500);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(ok, function () {});
        } else {
          var range = document.createRange();
          range.selectNodeContents(src);
          var sel = window.getSelection();
          sel.removeAllRanges();
          sel.addRange(range);
          try { document.execCommand("copy"); ok(); } catch (err) { /* select is enough */ }
        }
      });
    });
  }

  /* Advanced settings: Logs and MCP tabs appear only when ticked. Saved on the server. */
  function bindAdvanced() {
    var box = document.getElementById("advanced");
    if (!box) return;
    var form = box.closest("form");
    box.addEventListener("change", function () {
      var on = box.checked;
      document.querySelectorAll("[role=tab][data-advanced]").forEach(function (tab) {
        tab.hidden = !on;
        if (!on && tab.getAttribute("aria-selected") === "true") {
          var first = document.querySelector("[role=tab][data-tab]:not([hidden])");
          if (first) first.click();
        }
      });
      if (!form || !window.fetch) return;
      var body = new URLSearchParams(new FormData(form));
      body.set("advanced", on ? "1" : "0");
      fetch(form.getAttribute("action"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
        body: body.toString()
      }).catch(function () {});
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
    if (step.type === "approval") {
      step = { label: (step.label || "Action") + " (needs approval)", detail: step.detail,
               kind: "action", status: "pending" };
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

  /* Claude-style scroll: follow the newest message (and the growing thinking steps)
     while the reader is at the bottom; once they scroll up, stop and offer
     "Jump to latest". */
  var STICK_PX = 48;
  function nearBottom(el) {
    return el.scrollHeight - el.scrollTop - el.clientHeight <= STICK_PX;
  }
  function bindAutoscroll() {
    var box = document.getElementById("chat-scroll");
    var log = document.getElementById("chat-log");
    var jump = document.getElementById("jump-latest");
    if (!box || !log) return null;
    var state = { stick: true };
    function toBottom() { box.scrollTop = box.scrollHeight; }
    function sync() { if (jump) jump.hidden = state.stick; }
    box.addEventListener("scroll", function () {
      state.stick = nearBottom(box);
      sync();
    }, { passive: true });
    function grew() {
      if (state.stick) toBottom();
      else if (jump) jump.hidden = false;
    }
    if (window.MutationObserver) {
      new MutationObserver(grew).observe(log, { childList: true, subtree: true, characterData: true });
    }
    if (window.ResizeObserver) new ResizeObserver(grew).observe(log);
    if (jump) jump.addEventListener("click", function () {
      state.stick = true; toBottom(); sync();
    });
    toBottom();
    state.follow = function () { state.stick = true; toBottom(); sync(); };
    window.GVSChat = { nearBottom: nearBottom, state: state };
    return state;
  }

  /* The visible viewport height, for browsers without dvh (mobile keyboard). */
  function bindViewport() {
    if (!document.body.classList.contains("chat-page") || !window.visualViewport) return;
    if (window.CSS && CSS.supports && CSS.supports("height", "100dvh")) return;
    var set = function () {
      document.body.style.setProperty("--vvh", window.visualViewport.height + "px");
    };
    window.visualViewport.addEventListener("resize", set);
    set();
  }

  function bindSidebar() {
    var toggle = document.querySelector(".side-toggle");
    var side = document.getElementById("chat-side");
    if (!toggle || !side) return;
    function setOpen(open) {
      document.body.classList.toggle("side-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) { var first = side.querySelector("a"); if (first) first.focus(); }
    }
    toggle.addEventListener("click", function () {
      setOpen(!document.body.classList.contains("side-open"));
    });
    document.addEventListener("click", function (e) {
      if (!document.body.classList.contains("side-open")) return;
      if (side.contains(e.target) || toggle.contains(e.target)) return;
      if (e.target.closest && e.target.closest("dialog")) return;
      setOpen(false);
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && document.body.classList.contains("side-open")) {
        setOpen(false); toggle.focus();
      }
    });
  }

  /* A new conversation got its id from the server: keep it, fix the URL, list it. */
  function adoptConversation(cid, title) {
    var field = document.getElementById("conversation");
    if (!cid || !field || field.value === cid) return;
    field.value = cid;
    if (window.history && history.replaceState) history.replaceState(null, "", "/?c=" + cid);
    var list = document.getElementById("conv-list");
    if (!list) return;
    var none = document.querySelector(".conv-none");
    if (none) none.remove();
    [].forEach.call(list.querySelectorAll("a[aria-current]"), function (a) { a.removeAttribute("aria-current"); });
    var li = document.createElement("li");
    li.className = "conv";
    li.setAttribute("data-id", cid);
    var a = document.createElement("a");
    a.href = "/?c=" + cid;
    a.setAttribute("aria-current", "page");
    var t = document.createElement("span");
    t.className = "conv-title";
    var one = title.replace(/\s+/g, " ").trim();
    t.textContent = one.length > 60 ? one.slice(0, 59) + "…" : one;
    var d = document.createElement("small");
    d.className = "conv-date";
    d.textContent = new Date().toLocaleDateString(undefined, { month: "short", day: "numeric" });
    a.appendChild(t); a.appendChild(d); li.appendChild(a);
    list.insertBefore(li, list.firstChild);
  }

  /* Approval cards: fetched from the server (so they match a reload exactly), decided
     with fetch (CSRF form), and polled while pending for someone who can't decide. */
  function cardFrom(html) {
    var box = document.createElement("ol");
    box.innerHTML = html;
    return box.firstElementChild;
  }
  function setBadge(data) {
    // The Chat tab's pending-approvals badge (admins): the server sends the new count.
    if (!data || typeof data.pending !== "number") return;
    document.querySelectorAll(".chat-badge").forEach(function (b) {
      b.textContent = String(data.pending);
      b.setAttribute("data-pending", String(data.pending));
      b.setAttribute("aria-label", data.pending + " pending approvals");
      b.hidden = data.pending === 0;
    });
  }
  function syncSidebar(data) {
    // Keep the sidebar in step with a decision: the conversation's pending marker and its
    // Needs approval item go away (or count down) without a reload.
    if (!data || typeof data.conv_pending !== "number" || !data.conversation) return;
    var n = data.conv_pending;
    var word = n === 1 ? "approval" : "approvals";
    document.querySelectorAll("#needs-approval li.review, #conv-list li.conv").forEach(function (li) {
      if (li.getAttribute("data-id") !== data.conversation) return;
      var mark = li.querySelector(".pending-mark");
      if (li.classList.contains("review") && n === 0) { li.remove(); return; }
      if (!mark) return;
      if (n === 0) { mark.remove(); return; }
      mark.title = n + " pending " + word;
      var shown = mark.querySelector("[aria-hidden]");
      if (shown) shown.textContent = String(n);
      var sr = mark.querySelector(".sr-only");
      if (sr) sr.textContent = ", " + n + " pending " + word;
    });
    var group = document.getElementById("needs-approval");
    if (group && !group.querySelector("li")) {
      var head = document.getElementById("needs-approval-h");
      if (head) head.remove();
      group.remove();
    }
  }
  function placeFollowUp(card, data) {
    // The model's reply to the decision, under the card, once (a reload renders it too).
    if (!card || !data || !data.followup_html) return;
    var next = card.nextElementSibling;
    if (next && next.getAttribute("data-followup") === card.getAttribute("data-approval")) return;
    var reply = cardFrom(data.followup_html);
    reply.setAttribute("data-followup", card.getAttribute("data-approval"));
    card.after(reply);
  }
  function loadCard(id, existing) {
    return fetch("/chat/approvals/" + encodeURIComponent(id), {
      credentials: "same-origin", headers: { Accept: "application/json" }
    })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (data) {
        if (!data || !data.html) return null;
        setBadge(data);
        if (data.status !== "pending") syncSidebar(data);
        var li = cardFrom(data.html);
        var was = existing && existing.getAttribute("data-status");
        if (existing) existing.replaceWith(li);
        else { var log = document.getElementById("chat-log"); if (log) log.appendChild(li); }
        if (was === "pending" && data.status !== "pending") placeFollowUp(li, data);
        return li;
      })
      .catch(function () { return null; });
  }
  function bindApprovals() {
    document.addEventListener("submit", function (e) {
      var form = e.target;
      if (!form.classList || !form.classList.contains("approval-actions") || !window.fetch) return;
      e.preventDefault();
      var body = new URLSearchParams(new FormData(form));
      var btn = e.submitter;
      if (btn && btn.name) body.set(btn.name, btn.value);
      [].forEach.call(form.querySelectorAll("button"), function (b) { b.disabled = true; });
      var li = form.closest("li");
      fetch(form.getAttribute("action"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
        body: body.toString()
      })
        .then(function (resp) { if (!resp.ok) throw new Error("HTTP " + resp.status); return resp.json(); })
        .then(function (data) {
          if (!li || !data.html) return;
          var card = cardFrom(data.html);
          li.replaceWith(card);
          setBadge(data);
          syncSidebar(data);
          placeFollowUp(card, data);
        })
        .catch(function () {
          [].forEach.call(form.querySelectorAll("button"), function (b) { b.disabled = false; });
        });
    });
    setInterval(function () {
      if (document.hidden) return;
      document.querySelectorAll("li.approval[data-status=pending]").forEach(function (li) {
        if (li.querySelector("form")) return; // a bot admin decides; nothing to wait for
        loadCard(li.getAttribute("data-approval"), li);
      });
    }, 5000);
  }

  function bindChat() {
    var form = document.getElementById("chat-form");
    var input = document.getElementById("text");
    var log = document.getElementById("chat-log");
    var send = document.getElementById("chat-send");
    if (!form || !input || !log || !window.fetch) return;
    var scroller = bindAutoscroll();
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
      if (scroller) scroller.follow();  // sending always jumps to the newest message
      log.appendChild(row("tpl-you", text));
      var thinking = row("tpl-thinking", null);
      log.appendChild(thinking);
      input.value = "";
      send.disabled = true;
      var asked = [];
      var finish = function (data) {
        var li = row("tpl-bot", data.text || "");
        if (data.error) { li.classList.add("error"); li.setAttribute("role", "alert"); }
        var steps = thinking.querySelectorAll(".activity li");
        if (steps.length) li.appendChild(stepsToggle(steps));
        thinking.replaceWith(li);
        asked.forEach(function (id) { loadCard(id, null); });
      };
      var fail = function () {
        finish({ text: "The message didn't send. Check your connection and try again.", error: "network" });
      };
      var url = form.getAttribute("action") || window.location.pathname;
      var conv = document.getElementById("conversation");
      var body = new URLSearchParams({ text: text, conversation: conv ? conv.value : "" }).toString();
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
          adoptConversation(resp.headers.get("X-Conversation-Id") || "", text);
          var type = resp.headers.get("content-type") || "";
          if (!canStream || type.indexOf("text/event-stream") < 0 || !resp.body) {
            return resp.json().then(function (data) {
              adoptConversation(data.conversation || "", text);
              finish(data);
            });
          }
          return readEvents(resp.body, function (name, data) {
            if (name === "step") showStep(thinking, data);
            if (name === "step" && data.type === "approval" && data.id) asked.push(data.id);
            if (name === "reply") finish(data);
          }).then(function (gotReply) { if (!gotReply) fail(); });
        })
        .catch(fail)
        .then(function () {
          send.disabled = false;
          input.focus();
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

    tabs.forEach(function (btn) {
      var on = btn.getAttribute("aria-selected") === "true";
      btn.tabIndex = on ? 0 : -1;
      btn.addEventListener("click", function () { select(btn, false); });
      btn.addEventListener("keydown", function (e) {
        var shown = tabs.filter(function (t) { return !t.hidden; });
        var at = shown.indexOf(btn);
        var next = at;
        if (e.key === "ArrowRight") next = (at + 1) % shown.length;
        else if (e.key === "ArrowLeft") next = (at - 1 + shown.length) % shown.length;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = shown.length - 1;
        else return;
        e.preventDefault();
        select(shown[next], true);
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
      if (match && !match.hidden) select(match, false);
    }
  }

  function bindPasswordToggle() {
    document.querySelectorAll("[data-password-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = document.getElementById(btn.getAttribute("data-password-toggle"));
        if (!input) return;
        var show = input.type === "password";
        var apply = function () {
          input.type = show ? "text" : "password";
          btn.setAttribute("aria-pressed", show ? "true" : "false");
          var what = btn.getAttribute("data-toggle-label") || "password";
          btn.setAttribute("aria-label", (show ? "Hide " : "Show ") + what);
        };
        if (show) revealSaved(input, apply); else apply();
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
    bindModelPicker();
    bindModelGate();
    bindViewport();
    bindSidebar();
    bindChat();
    bindApprovals();
    bindAdvanced();
    bindDialogs();
    bindCopy();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
