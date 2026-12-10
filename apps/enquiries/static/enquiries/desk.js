/* Meeting desk: live list of visitors waiting for a Google Meet link, plus scheduled requests.
 * Polls a staff-only JSON endpoint, plays a sound and shows a notification for new unclaimed live
 * requests, shows who is handling each request, and lets staff claim, release, take over and paste
 * the link. No inline script, and visitor-supplied text only ever enters the page through
 * textContent (never as markup). */
(function () {
  "use strict";
  var root = document.getElementById("meeting-desk");
  if (!root) { return; }

  var dataUrl = root.dataset.dataUrl;
  var linkUrlTemplate = root.dataset.linkUrl;
  var claimUrlTemplate = root.dataset.claimUrl;
  var releaseUrlTemplate = root.dataset.releaseUrl;
  var completeUrlTemplate = root.dataset.completeUrl;
  var pollMs = (parseInt(root.dataset.poll, 10) || 4) * 1000;
  var canPaste = root.dataset.canPaste === "1";
  // Single mode: the same card and actions for one request, on its detail page. No alerts or
  // title flashing there (the header bell announces new requests on every page).
  var single = root.dataset.single === "1";
  // the desk page has its own token form; on a detail page the admin's form already carries one
  var csrfInput = document.querySelector("#desk-csrf input[name=csrfmiddlewaretoken]") ||
                  document.querySelector("input[name=csrfmiddlewaretoken]");
  var csrf = csrfInput ? csrfInput.value : "";

  var listEl = document.getElementById("desk-list");
  var emptyEl = document.getElementById("desk-empty");
  var schedListEl = document.getElementById("desk-sched-list");
  var schedEmptyEl = document.getElementById("desk-sched-empty");
  var statusEl = document.getElementById("desk-status");
  var bannerEl = document.getElementById("desk-banner");
  var enableBtn = document.getElementById("desk-enable");

  var baseTitle = document.title;
  var seen = null;            // ids already known; null until the first load (which is silent)
  var cards = {};             // id -> card object
  var serverOffsetMs = 0;     // server clock minus this browser's clock
  var audioCtx = null;
  var openCount = 0;
  var flashTimer = null;

  // ---------- alerts ----------
  function soundReady() {
    // the admin-wide player (common/admin/notifications.js) is the one that actually plays the tone
    if (window.ETAlerts) { return window.ETAlerts.soundReady(); }
    return !!audioCtx && audioCtx.state === "running";
  }

  function beep(times) {
    // The admin-wide alert sound (common/admin/notifications.js), so the desk and the bell sound the same.
    if (window.ETAlerts) { window.ETAlerts.arm(); window.ETAlerts.play(times); return; }
    if (!audioCtx) { return; }
    var t = audioCtx.currentTime + 0.05;
    for (var i = 0; i < times; i++) {
      var osc = audioCtx.createOscillator();
      var gain = audioCtx.createGain();
      osc.frequency.value = 880;
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.3, t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.25);
      osc.start(t);
      osc.stop(t + 0.3);
      t += 0.4;
    }
  }

  // One on/off setting for the desk and the bell in the header (remembered across reloads: the
  // browser only keeps the notification permission). The desk's older setting still counts.
  var PREF_KEY = "etAlertsOn";
  var OLD_PREF_KEY = "deskAlertsEnabled";
  function prefOn() {
    try {
      if (window.localStorage.getItem(OLD_PREF_KEY) === "1") {
        window.localStorage.setItem(PREF_KEY, "1");
        window.localStorage.removeItem(OLD_PREF_KEY);
      }
      return window.localStorage.getItem(PREF_KEY) === "1";
    } catch (e) { return false; }
  }
  function setPref() {
    try { window.localStorage.setItem(PREF_KEY, "1"); } catch (e) { /* storage blocked: fall back to the button */ }
  }

  // Browsers only let a page start sound after a click or key press, so after a reload the sound is armed
  // on the first interaction with the page instead of making the user press "Enable alerts" again.
  function armAudio() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (AC && !audioCtx) {
        audioCtx = new AC();
        audioCtx.onstatechange = refreshBanner;   // the browser can suspend it again, e.g. after a long idle
      }
      if (audioCtx) { audioCtx.resume().then(refreshBanner, refreshBanner); }
      if (window.ETAlerts) { window.ETAlerts.arm(); }
    } catch (e) { /* no audio available */ }
    refreshBanner();
  }

  function armOnFirstInteraction() {
    function once() {
      document.removeEventListener("pointerdown", once, true);
      document.removeEventListener("keydown", once, true);
      armAudio();
    }
    document.addEventListener("pointerdown", once, true);
    document.addEventListener("keydown", once, true);
  }

  function refreshBanner() {
    if (!bannerEl || !enableBtn) { return; }
    var notifOk = ("Notification" in window) && Notification.permission === "granted";
    var soundOn = soundReady();
    var remembered = prefOn() && notifOk;     // enabled on an earlier visit: nothing for the user to press
    var on = soundOn || remembered;
    bannerEl.className = "desk-banner " + (soundOn ? "desk-banner--on" : "desk-banner--off");
    if (soundOn) {
      bannerEl.textContent = "Alerts are on: you will hear the alert tone" + (notifOk ? " and get a desktop notification" : " (desktop notifications are blocked in this browser)") + " for each new request nobody is handling yet, on any admin page.";
    } else if (remembered) {
      bannerEl.textContent = "Notifications are allowed, but the SOUND is not active yet: click anywhere on this page (browsers require a click), then press Test sound.";
    } else {
      bannerEl.textContent = "Alerts are off. Turn them on to hear the alert tone and get a desktop notification when a visitor is waiting, on any admin page (also with the browser minimised).";
    }
    enableBtn.hidden = on && notifOk;
  }

  var testBtn = document.getElementById("desk-test");
  if (testBtn) {
    testBtn.addEventListener("click", function () {
      armAudio();
      if (window.ETAlerts) {
        window.ETAlerts.arm().then(function () { window.ETAlerts.play(2); refreshBanner(); }, refreshBanner);
        return;
      }
      var ctx = audioCtx;
      if (!ctx) { bannerEl.textContent = "This browser cannot play sound for the page."; return; }
      ctx.resume().then(function () { beep(2); refreshBanner(); });
    });
  }

  if (enableBtn) enableBtn.addEventListener("click", function () {
    // Browsers only allow sound and notification permission after a click.
    armAudio();
    if (window.ETAlerts) { window.ETAlerts.arm().then(function () { window.ETAlerts.play(1); refreshBanner(); }); }
    else if (audioCtx) { audioCtx.resume().then(function () { beep(1); }); }
    setPref();
    if ("Notification" in window && Notification.permission === "default") {
      Notification.requestPermission().then(refreshBanner);
    }
    refreshBanner();
  });

  function notify(title, item) {
    // One alert per request across all admin tabs and the header bell (they share this check).
    if (window.ETAlerts && title === "New Google Meet request" && !window.ETAlerts.claim("meet-" + item.id)) { return; }
    if (audioCtx && audioCtx.state !== "running") {
      audioCtx.resume().then(function () { beep(3); }, function () { /* still blocked until the next click */ });
    } else {
      beep(3);
    }
    if ("Notification" in window && Notification.permission === "granted") {
      try {
        var n = new Notification(title, {
          body: item.name + (item.product ? " · " + item.product : ""),
          tag: "meet-" + item.id,
          requireInteraction: true,
          silent: false
        });
        // same as the bell's notifications: a click opens this meeting request's page
        n.onclick = function () { window.focus(); if (item.admin_url) { window.location.href = item.admin_url; } n.close(); };
      } catch (e) { /* some browsers only allow notifications from a service worker */ }
    }
  }

  function updateTitle() {
    if (flashTimer) { clearInterval(flashTimer); flashTimer = null; }
    if (openCount === 0) { document.title = baseTitle; return; }
    var waiting = "(" + openCount + ") Meet request" + (openCount > 1 ? "s" : "") + " waiting";
    document.title = waiting;
    flashTimer = setInterval(function () {
      document.title = document.title === waiting ? "☎ New visitor waiting!" : waiting;
    }, 1000);
  }

  // ---------- rendering (textContent only) ----------
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) { node.className = cls; }
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }

  function formatWait(seconds) {
    var m = Math.floor(seconds / 60), s = seconds % 60;
    return (m ? m + "m " : "") + (s < 10 && m ? "0" : "") + s + "s";
  }

  function ago(seconds) {
    if (seconds === null || seconds === undefined) { return ""; }
    if (seconds < 60) { return seconds + "s ago"; }
    if (seconds < 3600) { return Math.floor(seconds / 60) + "m ago"; }
    return Math.floor(seconds / 3600) + "h ago";
  }

  function url(template, id) { return template.replace("__ID__", String(id)); }

  function post(template, id, body) {
    return fetch(url(template, id), {
      method: "POST",
      credentials: "same-origin",
      headers: {"X-CSRFToken": csrf, "Content-Type": "application/x-www-form-urlencoded"},
      body: body || ""
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (b) { return {ok: r.ok, body: b, status: r.status}; });
    });
  }

  function setMsg(node, text, ok) {
    node.textContent = text;
    node.className = "desk-msg" + (ok === true ? " desk-msg--ok" : ok === false ? " desk-msg--err" : "");
  }

  function buildCard(item) {
    var c = {id: item.id, kind: item.kind, item: item};
    c.el = el("div", "desk-card");
    c.waitEl = el("span", "desk-wait");
    c.el.appendChild(c.waitEl);
    // the same card as on the Meeting desk, also on a request's detail page
    c.el.appendChild(el("h3", null, item.name));

    var phoneLine = el("div", "desk-meta");
    var phoneLink = el("a", null, item.phone);
    phoneLink.href = "tel:" + String(item.phone).replace(/[^0-9+]/g, "");  // digits and + only
    phoneLine.appendChild(document.createTextNode("Phone: "));
    phoneLine.appendChild(phoneLink);
    phoneLine.appendChild(document.createTextNode("  ·  " + item.email));
    c.el.appendChild(phoneLine);

    if (item.kind === "scheduled" && item.preferred_at) {
      c.el.appendChild(el("div", "desk-meta", "Wants to meet: " + new Date(item.preferred_at).toLocaleString()));
    }
    if (item.product) { c.el.appendChild(el("div", "desk-meta", "Product: " + item.product)); }
    if (item.visitor_type) { c.el.appendChild(el("div", "desk-meta", "Visitor type: " + item.visitor_type)); }
    if (item.message) { c.el.appendChild(el("div", "desk-meta", item.message)); }

    c.ownerEl = el("div", "desk-meta desk-owner");
    c.el.appendChild(c.ownerEl);
    c.stateEl = el("div", "desk-meta");
    c.el.appendChild(c.stateEl);

    c.actionsEl = el("div", "desk-actions");
    c.msgEl = el("span", "desk-msg");
    if (canPaste) {
      c.claimBtn = el("button", "button", "I'll handle this");
      c.takeBtn = el("button", "button", "Take over");
      c.releaseBtn = el("button", "button", "Release");
      c.completeBtn = el("button", "button desk-complete", "Mark completed");
      [c.claimBtn, c.takeBtn, c.releaseBtn].forEach(function (b) { b.type = "button"; c.actionsEl.appendChild(b); });
      // Start the call from here: create a Google Meet room (then paste its link below), and once
      // the link has been sent, join it. Both open Google Meet in a new tab.
      c.createLink = el("a", "button desk-create", "Create Google Meet");
      c.createLink.href = "https://meet.google.com/new";
      c.joinLink = el("a", "button default desk-join", "Join meeting");
      [c.createLink, c.joinLink].forEach(function (a) {
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.title = "Opens Google Meet in a new tab";
        c.actionsEl.appendChild(a);
      });
      c.completeBtn.type = "button";
      c.actionsEl.appendChild(c.completeBtn);
      c.claimBtn.addEventListener("click", function () { doClaim(c, false); });
      c.takeBtn.addEventListener("click", function () {
        var who = c.item.claim.holder || "someone";
        if (window.confirm(who + " is handling this request. Take it over?")) { doClaim(c, true); }
      });
      c.releaseBtn.addEventListener("click", function () { doRelease(c); });
      c.completeBtn.addEventListener("click", function () {
        var enquiry = c.item.product ? " The product enquiry for " + c.item.product + " will be closed too." : "";
        if (window.confirm("Mark the request from " + c.item.name + " as completed?" + enquiry)) { doComplete(c); }
      });
      c.actionsEl.appendChild(c.msgEl);
      c.el.appendChild(c.actionsEl);

      // On a detail page the card sits inside the admin's own <form>: a nested <form> is not valid,
      // and Enter there would submit the admin form. So use a plain box and handle Enter here.
      c.form = el(single ? "div" : "form", "desk-form");
      c.input = el("input");
      c.input.type = "text";
      c.input.autocomplete = "off";
      c.input.setAttribute("aria-label", "Google Meet link for " + item.name);
      c.sendBtn = el("button", "button default", "Send link");
      c.sendBtn.type = single ? "button" : "submit";
      c.form.appendChild(c.input);
      c.form.appendChild(document.createTextNode(" "));
      c.form.appendChild(c.sendBtn);
      c.formMsg = el("span", "desk-msg");
      c.form.appendChild(c.formMsg);
      c.form.addEventListener("submit", function (ev) { ev.preventDefault(); sendLink(c); });
      if (single) {
        c.sendBtn.addEventListener("click", function () { sendLink(c); });
        c.input.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter") { ev.preventDefault(); sendLink(c); }
        });
      }
      c.el.appendChild(c.form);
    }

    if (!single) {   // on the detail page this would link to itself
      var detailWrap = el("div", "desk-meta");
      var detail = el("a", null, "Open full record");
      detail.href = item.admin_url;
      detailWrap.appendChild(detail);
      c.el.appendChild(detailWrap);
    }
    return c;
  }

  function updateCard(c, item) {
    c.item = item;
    c.createdMs = Date.parse(item.created_at);
    var claim = item.claim;
    c.done = !!item.meet_link;
    c.claimState = claim.state;
    // finished requests (only reachable in single mode: the desk lists open ones) offer no actions
    c.closed = item.status === "completed" || item.status === "cancelled";

    if (claim.state === "mine") {
      c.ownerEl.textContent = "You are handling this" + (claim.seconds_ago !== null ? " (since " + ago(claim.seconds_ago) + ")" : "");
    } else if (claim.state === "other") {
      c.ownerEl.textContent = claim.holder + " is handling this" + (claim.seconds_ago !== null ? " (since " + ago(claim.seconds_ago) + ")" : "");
    } else if (claim.holder) {
      c.ownerEl.textContent = "Last handled by " + claim.holder + " (claim expired)";
    } else {
      c.ownerEl.textContent = "Nobody is handling this yet";
    }

    if (c.closed) {
      c.stateEl.textContent = "This meeting is " + item.status + ". Nothing more to do here.";
    } else if (item.meet_link) {
      c.stateEl.textContent = "Link sent to the visitor" + (item.kind === "live" ? "'s page" : "") + (item.link_emailed ? " and emailed." : " (email pending).");
    } else {
      c.stateEl.textContent = item.kind === "live" ? "Waiting for a Meet link" : "Waiting for the team to confirm";
    }

    if (canPaste) {
      c.claimBtn.hidden = claim.state !== "none";
      c.takeBtn.hidden = claim.state !== "other";
      c.releaseBtn.hidden = claim.state !== "mine" || c.done;
      // Finishing needs the same ownership as pasting a link: take over first if a colleague has it.
      c.completeBtn.hidden = claim.state === "other";
      c.completeBtn.className = "button desk-complete" + (c.done ? " default" : "");
      // Only once the link was shared: finishing something that never started is almost always a mis-click.
      c.completeBtn.disabled = !c.done;
      c.completeBtn.title = c.done ? "" : "Send the Meet link first";
      var locked = claim.state === "other";
      c.input.disabled = locked;
      c.sendBtn.disabled = locked;
      c.input.placeholder = locked ? claim.holder + " is handling this" : "https://meet.google.com/abc-defg-hij";
      c.actionsEl.hidden = c.closed;
      // the server only stores real Google Meet links; check again before using one as a link
      var meetOk = /^https:\/\/meet\.google\.com\/[^\s]+$/.test(item.meet_link || "");
      c.joinLink.hidden = !meetOk;
      if (meetOk) { c.joinLink.href = item.meet_link; }
      c.createLink.hidden = !!item.meet_link || claim.state === "other";
      c.form.hidden = c.closed;
    }
  }

  function tickWaits() {
    var now = Date.now() + serverOffsetMs;
    Object.keys(cards).forEach(function (id) {
      var c = cards[id];
      var secs = Math.max(0, Math.floor((now - c.createdMs) / 1000));
      var cls = "desk-card";
      if (c.done || c.closed) {
        cls += " desk-card--done";
        c.waitEl.textContent = "";
      } else {
        if (c.kind === "live") { c.waitEl.textContent = "waiting " + formatWait(secs); }
        else { c.waitEl.textContent = ""; }
        if (c.claimState === "mine") { cls += " desk-card--mine"; }
        else if (c.claimState === "other") { cls += " desk-card--other"; }
        else if (c.kind === "live") { cls += secs > 180 ? " desk-card--urgent" : secs > 60 ? " desk-card--warn" : ""; }
      }
      c.el.className = cls;
    });
  }
  setInterval(tickWaits, 1000);

  function render(data) {
    serverOffsetMs = Date.parse(data.server_time) - Date.now();
    var present = {};
    var toAlert = null;
    var alertTitle = "";
    data.items.forEach(function (item) {
      present[item.id] = true;
      var c = cards[item.id];
      var isNew = !c;
      if (isNew) {
        c = cards[item.id] = buildCard(item);
        var parent = item.kind === "scheduled" ? schedListEl : listEl;
        parent.appendChild(c.el);
      }
      var wasClaimed = !isNew && c.claimState && c.claimState !== "none";
      updateCard(c, item);
      // Alert only for live requests that nobody is handling: a new one, or one whose claim lapsed.
      if (item.kind === "live" && !item.meet_link && item.claim.state === "none") {
        if (isNew && seen !== null) { toAlert = item; alertTitle = "New Google Meet request"; }
        else if (wasClaimed) { toAlert = item; alertTitle = "Request released: visitor still waiting"; }
      }
    });
    Object.keys(cards).forEach(function (id) {
      if (!present[id]) { cards[id].el.parentNode.removeChild(cards[id].el); delete cards[id]; }
    });
    // keep live cards newest first, scheduled soonest first (server order)
    var liveItems = data.items.filter(function (i) { return i.kind === "live"; });
    liveItems.forEach(function (item) { listEl.appendChild(cards[item.id].el); });
    var schedItems = data.items.filter(function (i) { return i.kind === "scheduled"; });
    schedItems.forEach(function (item) { schedListEl.appendChild(cards[item.id].el); });
    if (seen === null) { seen = {}; }
    data.items.forEach(function (item) { seen[item.id] = true; });

    openCount = liveItems.filter(function (i) { return !i.meet_link && i.claim.state !== "other" && i.claim.state !== "mine"; }).length;
    // counts in the section headings: each list scrolls, so not every card is in view
    var liveCount = document.getElementById("desk-live-count");
    var schedCount = document.getElementById("desk-sched-count");
    if (liveCount) { liveCount.textContent = String(liveItems.length); }
    if (schedCount) { schedCount.textContent = String(schedItems.length); }
    if (emptyEl) { emptyEl.hidden = liveItems.length > 0; }
    if (schedEmptyEl) { schedEmptyEl.hidden = schedItems.length > 0; }
    tickWaits();
    if (!single) {
      updateTitle();
      if (toAlert) { notify(alertTitle, toAlert); }
    }
    statusEl.textContent = "Updated " + new Date().toLocaleTimeString();
  }

  // ---------- actions ----------
  function doClaim(c, takeOver) {
    setMsg(c.msgEl, "...", null);
    post(claimUrlTemplate, c.id, takeOver ? "take_over=1" : "").then(function (res) {
      if (res.ok) { setMsg(c.msgEl, "", null); poll(true); }
      else { setMsg(c.msgEl, res.body.error || ("Could not claim (error " + res.status + ")."), false); poll(true); }
    }).catch(function () { setMsg(c.msgEl, "Network problem. Try again.", false); });
  }

  function doRelease(c) {
    post(releaseUrlTemplate, c.id).then(function (res) {
      if (res.ok) { setMsg(c.msgEl, "", null); poll(true); }
      else { setMsg(c.msgEl, res.body.error || ("Could not release (error " + res.status + ")."), false); }
    }).catch(function () { setMsg(c.msgEl, "Network problem. Try again.", false); });
  }

  function doComplete(c) {
    c.completeBtn.disabled = true;
    setMsg(c.msgEl, "...", null);
    post(completeUrlTemplate, c.id).then(function (res) {
      if (res.ok) { setMsg(c.msgEl, "Completed.", true); poll(true); }  // the card leaves on the next refresh
      else { setMsg(c.msgEl, res.body.error || ("Could not complete (error " + res.status + ")."), false); poll(true); }
    }).catch(function () {
      setMsg(c.msgEl, "Network problem. Try again.", false);
    }).then(function () { c.completeBtn.disabled = !c.done; });
  }

  function sendLink(c) {
    var link = c.input.value.trim();
    if (!link) { setMsg(c.formMsg, "Paste the Meet link first.", false); return; }
    c.sendBtn.disabled = true;
    setMsg(c.formMsg, "Sending...", null);
    post(linkUrlTemplate, c.id, "link=" + encodeURIComponent(link)).then(function (res) {
      if (res.ok) {
        c.input.value = "";
        setMsg(c.formMsg, res.body.changed ? "Sent. The visitor sees it now and gets an email." : "That link was already sent.", true);
        poll(true);
      } else {
        setMsg(c.formMsg, res.body.error || (res.status === 403 ? "Your role cannot send links." : "Could not send (error " + res.status + ")."), false);
        if (res.status === 409) { poll(true); }
      }
    }).catch(function () {
      setMsg(c.formMsg, "Network problem. Try again.", false);
    }).then(function () { c.sendBtn.disabled = c.claimState === "other"; });
  }

  var timer = null;
  function poll() {
    if (timer) { clearTimeout(timer); timer = null; }
    fetch(dataUrl, {credentials: "same-origin", cache: "no-store", headers: {"Accept": "application/json"}})
      .then(function (r) {
        if (r.status === 403 || r.redirected) { throw new Error("Please log in again."); }
        if (!r.ok) { throw new Error("Server error " + r.status); }
        return r.json();
      })
      .then(render)
      .catch(function (e) { statusEl.textContent = "Connection problem (" + e.message + "). Retrying..."; })
      .then(function () { timer = setTimeout(poll, pollMs); });
  }

  if (prefOn() && ("Notification" in window) && Notification.permission === "granted") { armOnFirstInteraction(); }
  refreshBanner();
  poll();
})();
