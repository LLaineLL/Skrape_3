// Manuālā likmju ievade kā Excel tabula (app/tabs/manuali.py): ielīmēšana no Excel vai bankas lapas.
// Viena vērtība — parastā ielīmēšana šūnā. Vairākas šūnas sadala:
//  • divas kolonnas „termiņš | likme” (piem., „3 mēn.<TAB>2,10”) — pēc termiņa;
//  • rinda ar termiņu virsrakstiem un zem tās likmes (piem., no rezultātu Excel faila) — pēc virsraksta;
//  • citādi — pēc kārtas no šīs šūnas pa labi.
// Bultiņas pa kreisi/labi un Enter pārvietojas pa šūnām kā Excel.
(function () {
  // „3”, „3 mēn.”, „12 months”, „1 gads”, „2 gadi” → mēneši; likme (ar komatu/punktu) → null
  function termOf(text) {
    const s = String(text || "").trim().toLowerCase();
    const m = s.match(/^(\d+)\s*(m|mēn|men|mēneši|mēnešiem|mēnesis|month|months|mo|g|gads|gadi|gadiem|gadu|y|year|years)?\.?$/);
    if (!m) return null;
    const n = parseInt(m[1], 10) * (m[2] && /^(g|y)/.test(m[2]) ? 12 : 1);
    return n >= 1 && n <= 600 ? n : null;
  }

  function setCell(cell, value) {
    cell.value = String(value || "").trim();
    // Shiny teksta lauks klausās „input” un „change”
    cell.dispatchEvent(new Event("input", { bubbles: true }));
    cell.dispatchEvent(new Event("change", { bubbles: true }));
  }

  document.addEventListener("paste", function (e) {
    const cell = e.target.closest && e.target.closest(".mg-cell");
    if (!cell) return;
    const text = (e.clipboardData || window.clipboardData).getData("text") || "";
    if (!/[\t\n]/.test(text.trim())) return;
    e.preventDefault();
    const rows = text.replace(/\r/g, "").split("\n").filter((r) => r.trim() !== "").map((r) => r.split("\t"));
    const table = cell.closest("table");
    const all = Array.from(table.querySelectorAll(".mg-cell"));
    const byTerm = (t) => all.find((c) => c.dataset.term && parseInt(c.dataset.term, 10) === t);

    // Divas kolonnas: termiņš | likme
    if (rows.length > 1 && rows.every((r) => r.length >= 2 && termOf(r[0]) !== null)) {
      rows.forEach((r) => { const c = byTerm(termOf(r[0])); if (c) setCell(c, r[1]); });
      return;
    }
    // Virsraksti ar termiņiem un zem tiem likmes (pirmā datu rinda)
    if (rows.length >= 2 && rows[0].filter((h) => termOf(h) !== null).length >= 2) {
      rows[0].forEach((h, i) => {
        const c = byTerm(termOf(h));
        if (c && rows[1][i] !== undefined) setCell(c, rows[1][i]);
      });
      return;
    }
    // Pēc kārtas no šīs šūnas (rinda vai kolonna)
    let i = all.indexOf(cell);
    rows.flat().forEach((v) => { if (i < all.length) setCell(all[i++], v); });
  });

  document.addEventListener("keydown", function (e) {
    const cell = e.target.closest && e.target.closest(".mg-cell");
    if (!cell) return;
    const all = Array.from(cell.closest("table").querySelectorAll(".mg-cell"));
    const i = all.indexOf(cell);
    let next = null;
    if (e.key === "Enter" || (e.key === "ArrowRight" && cell.selectionStart === cell.value.length)) next = all[i + 1];
    if (e.key === "ArrowLeft" && cell.selectionEnd === 0) next = all[i - 1];
    if (e.key === "Enter") e.preventDefault();
    if (next) { e.preventDefault(); next.focus(); next.select(); }
  });
})();
