/* Product admin form: the Sub-category list shows only the subcategories of the chosen Category.
   Options carry data-parent (see SubcategorySelect in apps/catalog/admin.py). The server still
   checks the pair on save (Product.clean). */
(function () {
  "use strict";

  function setup() {
    var category = document.getElementById("id_category");
    var sub = document.getElementById("id_sub_category");
    if (!category || !sub) return;
    var empty = sub.querySelector('option[value=""]');

    function update() {
      var parent = category.value;
      var shown = 0;
      Array.prototype.forEach.call(sub.options, function (opt) {
        if (!opt.value || !opt.dataset.parent) return; // the empty choice, or one just added via "+"
        var match = parent !== "" && opt.dataset.parent === parent;
        opt.hidden = !match;
        opt.disabled = !match;
        if (match) shown += 1;
        if (!match && opt.selected) sub.value = ""; // a subcategory of another category
      });
      if (empty) {
        empty.textContent = !parent ? "Choose a category first"
          : shown ? "---------" : "No subcategories for this category";
      }
    }

    category.addEventListener("change", update);
    update();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setup);
  } else {
    setup();
  }
})();
