/* Dashboard chart tooltips: any element with data-tip (points, donut slices, bars) shows its text
 * in a small floating box while hovered or focused. The charts also carry <title> elements, so the
 * numbers are still available without this script. Text goes in through textContent only. */
(function () {
  "use strict";
  var root = document.querySelector(".et-dashboard");
  if (!root) { return; }

  var tip = document.createElement("div");
  tip.className = "et-tooltip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.appendChild(tip);
  var current = null;

  function target(ev) {
    var node = ev.target;
    while (node && node !== root) {
      if (node.getAttribute && node.getAttribute("data-tip")) { return node; }
      node = node.parentNode;
    }
    return null;
  }

  function place(x, y) {
    var w = tip.offsetWidth, h = tip.offsetHeight;
    var left = Math.min(Math.max(8, x - w / 2), window.innerWidth - w - 8);
    var top = y - h - 14;
    if (top < 8) { top = y + 18; }
    tip.style.left = left + window.scrollX + "px";
    tip.style.top = top + window.scrollY + "px";
  }

  function show(node, x, y) {
    if (current && current !== node) { current.classList.remove("et-active"); }
    current = node;
    node.classList.add("et-active");
    tip.textContent = node.getAttribute("data-tip");
    tip.hidden = false;
    place(x, y);
  }

  function hide() {
    if (current) { current.classList.remove("et-active"); }
    current = null;
    tip.hidden = true;
  }

  root.addEventListener("mousemove", function (ev) {
    var node = target(ev);
    if (node) { show(node, ev.clientX, ev.clientY); } else if (current) { hide(); }
  });
  root.addEventListener("mouseleave", hide);
  root.addEventListener("focusin", function (ev) {
    var node = target(ev);
    if (!node) { return; }
    var r = node.getBoundingClientRect();
    show(node, r.left + r.width / 2, r.top);
  });
  root.addEventListener("focusout", hide);
  window.addEventListener("scroll", hide, { passive: true });
})();
