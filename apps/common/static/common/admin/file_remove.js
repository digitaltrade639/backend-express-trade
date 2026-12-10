// "Remove" button next to a file input: drops a file chosen but not saved yet.
document.addEventListener("click", function (event) {
  const button = event.target.closest(".file-remove");
  if (!button) return;
  const input = document.getElementById(button.dataset.for);
  if (input) {
    input.value = "";
    button.hidden = true;
  }
});
document.addEventListener("change", function (event) {
  const input = event.target;
  if (input.type !== "file") return;
  const button = document.querySelector('.file-remove[data-for="' + input.id + '"]');
  if (button) button.hidden = !input.files.length;
});
