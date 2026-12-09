"use strict";
document.getElementById("save-event")?.addEventListener("click", () => {
  const details = ["h1", ".event-when", ".event-place", ".section-body"].flatMap(selector =>
    [...document.querySelectorAll(selector)].map(node => node.innerText));
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([details.join("\n\n")], {type:"text/plain;charset=utf-8"}));
  link.download = "event-details.txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
const catalog = document.querySelector("#catalog");
if (catalog) {
  const cards = [...catalog.querySelectorAll(".gear")];
  const selected = () => cards.filter(card => card.querySelector("input").checked);
  const money = cents => (cents / 100).toLocaleString("en-US", {style:"currency",currency:"USD"});
  const search = catalog.querySelector("[type=search]");
  const category = catalog.querySelector("select");
  const budget = Number(catalog.dataset.budget) * 100;
  const download = document.querySelector("#download");
  const tally = catalog.querySelector("output");
  const count = document.createTextNode("");
  const fallback = document.createElement("span");
  const flow = document.createElement("number-flow");
  flow.setAttribute("aria-hidden","true");
  const balance = document.createTextNode("");
  tally.replaceChildren(count, fallback, flow, balance);
  let enhanced = false;
  if (window.customElements) customElements.whenDefined("number-flow").then(() => {
    flow.locales = "en-US";
    flow.format = {style:"currency",currency:"USD"};
    enhanced = true;
    update();
    fallback.className = "visually-hidden";
  });
  function update() {
    const choice = selected();
    const total = choice.reduce((n, card) => n + Number(card.dataset.cents), 0);
    const difference = budget - total;
    count.textContent = choice.length + " selected · ";
    fallback.textContent = money(total);
    if (enhanced) flow.update(total / 100);
    balance.textContent = budget ? " · " + money(Math.abs(difference)) + (difference < 0 ? " over budget" : " remaining") : "";
    download.disabled = !choice.length;
    const needle = search.value.trim().toLowerCase();
    for (const card of cards) {
      card.hidden = (category.value && category.value !== card.dataset.category) ||
                    !card.textContent.toLowerCase().includes(needle);
    }
    document.querySelector("#empty").hidden = cards.some(card => !card.hidden);
  }
  catalog.addEventListener("input", update);
  catalog.addEventListener("change", update);
  download.addEventListener("click", () => {
    const quote = s => '"' + (/^\s*[=+\-@]/.test(s) ? "'" : "") + s.replaceAll('"','""') + '"';
    const lines = [["Name","Category","USD"], ...selected().map(card =>
      [card.querySelector("b").textContent, card.dataset.category, (Number(card.dataset.cents)/100).toFixed(2)])];
    const blob = new Blob([lines.map(row => row.map(quote).join(",")).join("\r\n")], {type:"text/csv;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob); link.download = "selection.csv"; link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  update();
}
