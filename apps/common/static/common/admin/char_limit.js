/* Admin text inputs with data-char-limit get a live "used / limit" counter under them, lined up
   with the box's right edge (box and counter share an inline-block wrapper). The box and
   the counter turn red when the limit is reached, or when an older saved value is already over it.
   The server still checks the length on save. */
(function () {
  "use strict";

  function setup(input) {
    if (input.dataset.charLimitReady) return;
    input.dataset.charLimitReady = "1";
    var limit = parseInt(input.dataset.charLimit, 10);
    var counter = document.createElement("div");
    counter.className = "char-limit-counter";
    counter.setAttribute("aria-live", "polite");
    var wrap = document.createElement("span");
    wrap.className = "char-limit-wrap";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    wrap.appendChild(counter);

    function update() {
      var used = input.value.length;
      var full = used >= limit;
      input.classList.toggle("char-limit-reached", full);
      counter.classList.toggle("char-limit-reached", full);
      counter.textContent = used + " / " + limit + (used > limit ? " - too long, please shorten"
                                                    : full ? " - limit reached" : "");
    }

    input.addEventListener("input", update);
    update();
  }

  function setupAll() {
    document.querySelectorAll("[data-char-limit]").forEach(setup);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupAll);
  } else {
    setupAll();
  }
})();
