/* Polls the meeting notifications endpoint for the bell (common/admin/notifications.js).
 * Runs in a Web Worker because browsers slow down timers in background tabs and minimised windows
 * far more than in workers, and alerts must still arrive then. The page tells it the URL; the
 * server's answer says how often to poll (poll_seconds). Cookies are sent (same origin). */
"use strict";

var url = null;
var intervalMs = 10000;
var timer = null;
var busy = false;

function schedule() {
  if (timer) { clearTimeout(timer); }
  timer = setTimeout(poll, intervalMs);
}

function poll() {
  if (!url || busy) { return; }
  busy = true;
  fetch(url, { credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json" } })
    .then(function (r) {
      if (r.redirected || r.status === 403) { throw new Error("Please log in again."); }
      if (!r.ok) { throw new Error("Server error " + r.status); }
      return r.json();
    })
    .then(function (data) {
      if (data.poll_seconds) { intervalMs = Math.max(3, data.poll_seconds) * 1000; }
      self.postMessage({ data: data });
    })
    .catch(function (e) { self.postMessage({ error: "Connection problem: " + e.message }); })
    .then(function () { busy = false; schedule(); });
}

self.onmessage = function (ev) {
  var msg = ev.data || {};
  if (msg.url) {
    url = msg.url;
    if (msg.intervalMs) { intervalMs = msg.intervalMs; }
    poll();
  } else if (msg.now) {
    poll();
  }
};
