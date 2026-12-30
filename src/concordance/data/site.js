// Shows the parse behind an example, and filters lists of patterns.
// Parses are loaded as scripts so that the site also works from a folder.
const parses = {}, waiting = {};
function parsesLoaded(name, sentences) {
  parses[name] = sentences;
  (waiting[name] || []).forEach(f => f());
}
function cell(row, tag, text) {
  const c = document.createElement(tag);
  c.textContent = text;
  row.appendChild(c);
}
function parseTable(words) {
  const box = document.createElement("div"), table = document.createElement("table");
  box.className = "parse";
  const head = table.insertRow();
  ["", "word", "dictionary form", "part of speech", "form", "depends on", "as"].forEach(t => cell(head, "th", t));
  words.forEach((w, i) => {
    const row = table.insertRow(), governor = words[w[4] - 1];
    [i + 1, w[0], w[1], w[2], w[3], governor ? `${governor[0]} (${w[4]})` : "", `${w[6]} (${w[5]})`]
      .forEach(t => cell(row, "td", t));
  });
  box.appendChild(table);
  return box;
}
document.addEventListener("click", e => {
  const button = e.target.closest("button[data-s]");
  if (!button) return;
  const item = button.closest("li, td"), open = item.querySelector(".parse");
  if (open) { open.remove(); button.setAttribute("aria-expanded", "false"); return; }
  const [text, n] = button.dataset.s.split(":"), size = 200;
  const name = `${text}-${Math.floor((n - 1) / size)}`;
  const show = () => {
    if (item.querySelector(".parse")) return;
    item.appendChild(parseTable(parses[name][(n - 1) % size]));
    button.setAttribute("aria-expanded", "true");
  };
  if (parses[name]) return show();
  if (waiting[name]) return waiting[name].push(show);
  waiting[name] = [show];
  const s = document.createElement("script");
  s.src = `${document.body.dataset.root}parses/${name}.js`;
  document.head.appendChild(s);
});
document.addEventListener("input", e => {
  if (e.target.id !== "filter") return;
  const q = e.target.value.toLowerCase();
  document.querySelectorAll("details.pat").forEach(d => {
    d.hidden = !d.querySelector("summary").textContent.toLowerCase().includes(q);
  });
});
