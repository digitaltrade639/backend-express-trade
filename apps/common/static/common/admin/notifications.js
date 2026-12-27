/* Admin alerts: the alert sounds for the whole admin, and the notifications bell (meetings and
 * new enquiries).
 *
 * window.ETAlerts (used by the bell and by the meeting desk, enquiries/desk.js):
 *   arm()        unlock sound; browsers only allow it after a click or key press on the page
 *   play(times, sound)  an alert tone, played `times` times in a row. sound "meeting" (default,
 *                common/admin/notify_tone.mp3) or "enquiry" (common/admin/enquiry_tone.mp3: three
 *                quick rising notes, so staff can tell a new enquiry from a meeting by ear)
 *   claim(key)   true the first time a key is claimed in this browser (all tabs share it), so one
 *                meeting gives one sound and one notification even with several admin tabs open
 *   notify(...)  desktop notification; shown by the operating system, so it also appears when the
 *                browser is minimised or another tab is in front
 *
 * The bell polls from a Web Worker: browsers slow down timers in hidden tabs, much less in workers.
 * Visitor-supplied text only ever enters the page through textContent (never as markup).
 */
(function () {
  "use strict";

  // ---------------------------------------------------------------- sound
  // The tone is decoded into Web Audio (not an <audio> element): it then follows the same unlock
  // rules as before and keeps playing reliably in a background tab.
  var script = document.currentScript;
  var TONE_URLS = { meeting: script && script.dataset.tone, enquiry: script && script.dataset.toneEnquiry };
  var GAP_S = 0.25;               // silence between repeats of the tone
  var ctx = null;
  var toneBuffers = {};           // decoded tones by sound name
  var toneLoading = null;         // promise while they are being fetched and decoded
  var PREF_KEY = "etAlertsOn";

  function loadOne(name) {
    if (toneBuffers[name] || !TONE_URLS[name]) { return Promise.resolve(); }
    return fetch(TONE_URLS[name], { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) { throw new Error("tone " + r.status); } return r.arrayBuffer(); })
      .then(function (bytes) {
        // Safari only has the callback form of decodeAudioData
        return new Promise(function (ok, fail) { ctx.decodeAudioData(bytes, ok, fail); });
      })
      .then(function (buffer) { toneBuffers[name] = buffer; })
      .catch(function () { /* fall back to the built-in chime below */ });
  }

  function loadTone() {
    if (toneLoading || !ctx) { return toneLoading || Promise.resolve(); }
    if (toneBuffers.meeting && (toneBuffers.enquiry || !TONE_URLS.enquiry)) { return Promise.resolve(); }
    toneLoading = Promise.all([loadOne("meeting"), loadOne("enquiry")])
      .then(function () { toneLoading = null; });
    return toneLoading;
  }

  function arm() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (AC && !ctx) { ctx = new AC(); }
      loadTone();
      if (ctx && ctx.state !== "running") { return ctx.resume(); }
    } catch (e) { /* no audio in this browser */ }
    return Promise.resolve();
  }

  function soundReady() { return !!ctx && ctx.state === "running"; }

  // Fallback only, if a tone file cannot be loaded: a two-note chime (E5 then A5) for meetings,
  // three quick rising notes (C6 E6 G6) for enquiries.
  function tone(start, freq, length, out) {
    [[freq, "sine", 0.55], [freq * 2, "triangle", 0.18]].forEach(function (layer) {
      var osc = ctx.createOscillator();
      var gain = ctx.createGain();
      osc.type = layer[1];
      osc.frequency.value = layer[0];
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(layer[2], start + 0.015);
      gain.gain.setValueAtTime(layer[2], start + length * 0.35);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
      osc.connect(gain);
      gain.connect(out);
      osc.start(start);
      osc.stop(start + length + 0.05);
    });
  }

  var pending = {};  // chimes by sound the browser would not play yet (no click on this page so far)
  var nextFree = 0;  // when the tone playing now ends, so a second sound waits for the first

  function keep(sound, times) { pending[sound] = Math.max(pending[sound] || 0, times); }

  function play(times, sound) {
    times = times || 1;
    sound = sound === "enquiry" ? "enquiry" : "meeting";
    if (!ctx) { arm(); }          // allowed straight away if the browser already trusts this site
    if (!ctx) { keep(sound, times); return; }
    var go = function () {
      (toneLoading || loadTone()).then(function () {
        var t = Math.max(ctx.currentTime + 0.05, nextFree);
        var i;
        var buffer = toneBuffers[sound];
        if (buffer) {
          for (i = 0; i < times; i++) {
            var src = ctx.createBufferSource();
            src.buffer = buffer;
            src.connect(ctx.destination);
            src.start(t);
            t += buffer.duration + GAP_S;
          }
          nextFree = t;
          return;
        }
        var out = ctx.createDynamicsCompressor();
        out.threshold.value = -12;
        out.ratio.value = 4;
        out.connect(ctx.destination);
        for (i = 0; i < times; i++) {
          if (sound === "enquiry") {
            tone(t, 1046.5, 0.3, out);          // C6
            tone(t + 0.13, 1318.5, 0.3, out);   // E6
            tone(t + 0.26, 1568, 0.5, out);     // G6
          } else {
            tone(t, 659.25, 0.42, out);         // E5
            tone(t + 0.2, 880, 0.6, out);       // A5
          }
          t += 1.0;
        }
        nextFree = t;
      });
    };
    if (ctx.state === "running") { go(); return; }
    ctx.resume().then(function () {
      if (ctx.state === "running") { go(); } else { keep(sound, times); }
    }, function () { keep(sound, times); });
    // Some browsers neither run nor reject until a click: keep the chime for the first click.
    setTimeout(function () { if (ctx.state !== "running") { keep(sound, times); } }, 300);
  }

  // Play chimes that arrived before the first click on this page (each item is announced once only).
  function playPending() {
    if (!ctx || ctx.state !== "running") { return; }
    var waiting = pending;
    pending = {};
    if (waiting.meeting) { play(waiting.meeting, "meeting"); }
    if (waiting.enquiry) { play(waiting.enquiry, "enquiry"); }
  }

  // ---------------------------------------------------------------- once per meeting, across tabs
  var SEEN_KEY = "etAlerted";
  var SEEN_DAYS = 2;

  function readSeen() {
    try { return JSON.parse(window.localStorage.getItem(SEEN_KEY) || "{}") || {}; } catch (e) { return {}; }
  }

  function claim(key) {
    var seen = readSeen();
    if (seen[key]) { return false; }
    var cutoff = Date.now() - SEEN_DAYS * 86400000;
    Object.keys(seen).forEach(function (k) { if (seen[k] < cutoff) { delete seen[k]; } });
    seen[key] = Date.now();
    try { window.localStorage.setItem(SEEN_KEY, JSON.stringify(seen)); } catch (e) { /* storage blocked */ }
    return true;
  }

  function alertsOn() {
    try { return window.localStorage.getItem(PREF_KEY) === "1"; } catch (e) { return false; }
  }

  function notifyAllowed() { return ("Notification" in window) && Notification.permission === "granted"; }

  function notify(title, body, tag, url, urgent) {
    if (!notifyAllowed()) { return; }
    try {
      var n = new Notification(title, {
        body: body, tag: tag, renotify: false, requireInteraction: !!urgent, silent: false,
        icon: document.querySelector("link[rel=icon]") ? document.querySelector("link[rel=icon]").href : undefined
      });
      n.onclick = function () {
        window.focus();
        if (url) { window.location.href = url; }
        n.close();
      };
    } catch (e) { /* some browsers only allow notifications from a service worker */ }
  }

  window.ETAlerts = { arm: arm, play: play, claim: claim, notify: notify, soundReady: soundReady };

  // Sound must be unlocked again on every page load; do it on the first click or key press.
  function armOnFirstInteraction() {
    function once() {
      document.removeEventListener("pointerdown", once, true);
      document.removeEventListener("keydown", once, true);
      arm().then(function () { playPending(); refreshAlerts(); }, refreshAlerts);
    }
    document.addEventListener("pointerdown", once, true);
    document.addEventListener("keydown", once, true);
  }

  // ---------------------------------------------------------------- bell
  var bell = document.getElementById("et-bell");
  var refreshAlerts = function () {};
  if (!bell) { armOnFirstInteraction(); return; }

  var btn = document.getElementById("et-bell-btn");
  var panel = document.getElementById("et-bell-panel");
  var badge = document.getElementById("et-bell-badge");
  var label = document.getElementById("et-bell-label");
  var listEl = document.getElementById("et-bell-list");
  var emptyEl = document.getElementById("et-bell-empty");
  var statusEl = document.getElementById("et-bell-status");
  var alertsText = document.getElementById("et-bell-alerts-text");
  var enableBtn = document.getElementById("et-bell-enable");
  var testBtn = document.getElementById("et-bell-test");
  var dataUrl = bell.dataset.url;
  // Requests older than this when first seen are not announced (e.g. the backlog on the first visit).
  var ANNOUNCE_WINDOW_MS = 30 * 60 * 1000;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) { node.className = cls; }
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }

  function ago(iso) {
    var s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
    if (s < 60) { return "just now"; }
    if (s < 3600) { return Math.floor(s / 60) + " min ago"; }
    if (s < 86400) { return Math.floor(s / 3600) + " h ago"; }
    return Math.floor(s / 86400) + " d ago";
  }

  function when(iso) {
    try { return new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); }
    catch (e) { return iso; }
  }

  refreshAlerts = function () {
    var on = alertsOn();
    var sound = soundReady();
    var desktop = notifyAllowed();
    var denied = ("Notification" in window) && Notification.permission === "denied";
    var parts = [];
    if (!on) {
      parts.push("Alerts are off. Turn them on to hear a sound and get a desktop notification for every new meeting request and enquiry, even when the browser is minimised. Enquiries have their own sound.");
    } else {
      parts.push(desktop ? "Desktop notifications: on." : (denied ? "Desktop notifications are blocked in this browser's site settings." : "Desktop notifications: not allowed yet."));
      parts.push(sound ? "Sound: on." : "Sound: click anywhere on the page once to switch it on (browsers require a click).");
    }
    alertsText.textContent = parts.join(" ");
    enableBtn.hidden = on && (desktop || denied) && sound;
    bell.classList.toggle("et-bell--muted", !on);
  };

  enableBtn.addEventListener("click", function () {
    try { window.localStorage.setItem(PREF_KEY, "1"); } catch (e) { /* storage blocked */ }
    arm().then(function () { play(1); refreshAlerts(); });
    if (("Notification" in window) && Notification.permission === "default") {
      Notification.requestPermission().then(refreshAlerts, refreshAlerts);
    }
    refreshAlerts();
  });

  testBtn.addEventListener("click", function () {   // the meeting sound, then the enquiry sound
    arm().then(function () { play(1, "meeting"); play(1, "enquiry"); refreshAlerts(); });
  });

  function setOpen(open) {
    panel.hidden = !open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) { refreshAlerts(); }
  }
  btn.addEventListener("click", function (ev) { ev.stopPropagation(); setOpen(panel.hidden); });
  panel.addEventListener("click", function (ev) { ev.stopPropagation(); });
  document.addEventListener("click", function () { setOpen(false); });
  document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { setOpen(false); } });

  function render(data) {
    var count = data.count || 0;
    badge.hidden = count === 0;
    badge.textContent = count > 99 ? "99+" : String(count);
    label.textContent = count ? count + " item" + (count > 1 ? "s" : "") + " need attention" : "Notifications";
    bell.classList.toggle("et-bell--hot", count > 0);

    listEl.textContent = "";
    data.items.forEach(function (item) {
      var li = el("li", "et-bell-item" + (item.needs_action ? " et-bell-item--new" : ""));
      var a = el("a");
      a.href = item.url;
      var top = el("div", "et-bell-row");
      // Live requests are tagged "New" until someone pastes the Meet link; then the tag goes.
      var isEnquiry = item.kind === "enquiry" || item.kind === "contact";
      if (isEnquiry) {
        top.appendChild(el("span", "et-bell-kind et-bell-kind--enquiry", item.kind === "contact" ? "Contact" : "Enquiry"));
      } else if (item.kind === "scheduled") {
        top.appendChild(el("span", "et-bell-kind et-bell-kind--scheduled", "Scheduled"));
      } else if (!item.has_link) {
        top.appendChild(el("span", "et-bell-kind et-bell-kind--new", "New"));
      }
      top.appendChild(el("span", "et-bell-name", item.name));
      top.appendChild(el("span", "et-bell-ago", ago(item.created_at)));
      a.appendChild(top);
      var info = [];
      if (item.product) { info.push(item.product); }
      if (item.kind === "scheduled" && item.preferred_at) { info.push("wants " + when(item.preferred_at)); }
      if (isEnquiry) {
        if (item.contact_by) { info.push("by " + item.contact_by.toLowerCase()); }
        if (item.preferred_at) { info.push("call back " + when(item.preferred_at)); }
        info.push(item.kind === "contact" ? "New message" : "New enquiry");
      } else if (item.needs_action) {
        info.push(item.kind === "live" ? "Visitor waiting for a link" : "To confirm");
      } else if (item.kind === "live" && item.has_link) {
        info.push("Link sent" + (item.handled_by ? " by " + item.handled_by : ""));
      } else {
        info.push(item.handled_by ? item.handled_by + " is handling it" : item.status);
      }
      a.appendChild(el("div", "et-bell-info", info.join(" · ")));
      li.appendChild(a);
      listEl.appendChild(li);
    });
    emptyEl.hidden = data.items.length > 0;
    statusEl.textContent = "Updated " + new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

    // Announce each item that needs someone, once, in whichever admin tab sees it first.
    // Meetings keep their tone; enquiries and contact messages have their own (see play()).
    if (!alertsOn()) { return; }
    var fresh = data.items.filter(function (item) {
      var key = item.kind === "enquiry" ? "enq-" + item.id : item.kind === "contact" ? "contact-" + item.id : "meet-" + item.id;
      item.alertKey = key;
      return item.needs_action && Date.now() - Date.parse(item.created_at) < ANNOUNCE_WINDOW_MS && claim(key);
    });
    if (!fresh.length) { return; }
    var meetings = fresh.filter(function (i) { return i.kind === "live" || i.kind === "scheduled"; });
    var enquiries = fresh.filter(function (i) { return i.kind === "enquiry" || i.kind === "contact"; });
    if (meetings.length) { play(meetings.some(function (i) { return i.kind === "live"; }) ? 3 : 2, "meeting"); }
    if (enquiries.length) { play(2, "enquiry"); }
    meetings.forEach(function (item) {
      notify(item.kind === "live" ? "Visitor waiting for a Google Meet link" : "New scheduled meeting request",
             item.name + (item.product ? " · " + item.product : "") +
               (item.kind === "scheduled" && item.preferred_at ? " · " + when(item.preferred_at) : ""),
             "meet-" + item.id, item.url, item.kind === "live");   // click opens the meeting request's page
    });
    enquiries.forEach(function (item) {
      notify(item.kind === "contact" ? "New contact message" : "New product enquiry",
             item.name + (item.product ? " · " + item.product : "") + (item.contact_by ? " · " + item.contact_by : ""),
             item.alertKey, item.url, false);   // click opens the enquiry's page
    });
  }

  function showError(message) { statusEl.textContent = message; }

  // ---- polling: in a worker when possible (keeps going in a hidden or minimised window)
  var fallbackTimer = null;
  function pollHere(intervalMs) {
    fetch(dataUrl, { credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json" } })
      .then(function (r) {
        if (r.redirected || r.status === 403) { throw new Error("Please log in again."); }
        if (!r.ok) { throw new Error("Server error " + r.status); }
        return r.json();
      })
      .then(render)
      .catch(function (e) { showError(e.message); })
      .then(function () { fallbackTimer = setTimeout(function () { pollHere(intervalMs); }, intervalMs); });
  }

  var worker = null;
  try {
    if (window.Worker && bell.dataset.worker) {
      worker = new Worker(bell.dataset.worker);
      worker.onmessage = function (ev) {
        if (ev.data && ev.data.data) { render(ev.data.data); }
        else if (ev.data && ev.data.error) { showError(ev.data.error); }
      };
      worker.onerror = function () { worker = null; pollHere(10000); };
      worker.postMessage({ url: new URL(dataUrl, window.location.href).href, intervalMs: 10000 });
    }
  } catch (e) { worker = null; }
  if (!worker) { pollHere(10000); }

  // Check straight away when the admin comes back to the front.
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden && worker) { worker.postMessage({ now: true }); }
  });

  if (alertsOn()) { armOnFirstInteraction(); }
  refreshAlerts();
})();
