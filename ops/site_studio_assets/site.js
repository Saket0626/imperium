"use strict";
const catalog = document.querySelector("#catalog");
if (catalog) {
  const cards = [...catalog.querySelectorAll(".gear")];
  const selected = () => cards.filter(card => card.querySelector("input").checked);
  const money = cents => (cents / 100).toLocaleString("en-US", {style:"currency",currency:"USD"});
  const search = catalog.querySelector("[type=search]");
  const category = catalog.querySelector("select");
  const budget = Number(catalog.dataset.budget) * 100;
  const download = document.querySelector("#download");
  function update() {
    const choice = selected();
    const total = choice.reduce((n, card) => n + Number(card.dataset.cents), 0);
    const difference = budget - total;
    let summary = choice.length + " selected · " + money(total);
    if (budget) summary += " · " + money(Math.abs(difference)) + (difference < 0 ? " over budget" : " remaining");
    catalog.querySelector("output").textContent = summary;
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
