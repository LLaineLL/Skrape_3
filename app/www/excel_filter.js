// Excel automātiskais filtrs tabulām .xf-table (app/excel_grid.py): poga ▾ kolonnas virsrakstā atver
// vērtību sarakstu ar izvēles rūtiņām un meklēšanu. Filtrēšana notiek tikai pārlūkā; filtri tiek atcerēti
// katrai tabulai (data-key) un kolonnai arī pēc tam, kad Shiny tabulu pārzīmē.
(function () {
  const EMPTY = "(Tukšas)";
  const state = {};  // {tabulas atslēga: {kolonna: Set(izslēgtās vērtības)}}
  let popup = null;

  const text = (td) => (td ? td.textContent.trim() : "");
  const filtersOf = (table) => (state[table.dataset.key] = state[table.dataset.key] || {});
  // Kolonnu virsraksti — pēdējā galvenes rindā (virs tās var būt grupu virsraksti)
  const headers = (table) => Array.from(table.tHead.rows[table.tHead.rows.length - 1].cells);

  // Vai rinda atbilst visiem filtriem (izņemot kolonnu skip — tās vērtību sarakstam)
  function passes(table, tr, skip) {
    const filters = filtersOf(table);
    return headers(table).every((th, i) => {
      const f = th.dataset.col !== undefined && i !== skip ? filters[th.dataset.col] : null;
      return !f || !f.has(text(tr.cells[i]));
    });
  }

  // Kolonnas .xf-merged kā apvienotās šūnas: redzamajās rindās vērtība, kas sakrīt ar iepriekšējo rindu
  // (arī visās iepriekšējās šādās kolonnās), netiek rādīta; jaunas grupas sākumā — biezāka līnija
  function merge(table, visible) {
    const cols = headers(table).map((th, i) => (th.classList.contains("xf-merged") ? i : -1)).filter((i) => i >= 0);
    if (!cols.length) return;
    let prev = null;
    visible.forEach((tr) => {
      let same = !!prev;
      cols.forEach((i, k) => {
        same = same && text(tr.cells[i]) === text(prev.cells[i]);
        tr.cells[i].classList.toggle("xf-same", same);
        if (k === 0) tr.classList.toggle("xf-group-start", !same && !!prev);
      });
      prev = tr;
    });
  }

  function apply(table) {
    const filters = filtersOf(table);
    headers(table).forEach((th) => {
      const f = filters[th.dataset.col];
      th.classList.toggle("xf-active", !!(f && f.size));
    });
    const rows = Array.from(table.tBodies[0].rows);
    let shown = 0;
    rows.forEach((tr) => {
      const ok = passes(table, tr, -1);
      tr.style.display = ok ? "" : "none";
      if (ok) shown++;
    });
    merge(table, rows.filter((tr) => tr.style.display !== "none"));
    const count = table.closest(".xf-wrap").parentNode.querySelector(".xf-count");
    if (!count) return;
    count.innerHTML = "";
    if (shown === rows.length) return;
    count.append(`Rādītas ${shown} no ${rows.length} rindām. `);
    const clear = document.createElement("a");
    clear.href = "#";
    clear.textContent = "Notīrīt visus filtrus";
    clear.onclick = (ev) => { ev.preventDefault(); state[table.dataset.key] = {}; apply(table); };
    count.append(clear);
  }

  function sortValues(values) {
    const numeric = values.every((v) => v === "" || !isNaN(Number(v)));
    return values.sort((a, b) => {
      if (a === "" || b === "") return a === "" ? 1 : -1;  // tukšās — beigās, kā Excel
      return numeric ? Number(a) - Number(b) : a.localeCompare(b, "lv");
    });
  }

  function close() {
    if (popup) popup.remove();
    popup = null;
  }

  function open(btn) {
    close();
    const th = btn.closest("th"), table = th.closest("table"), col = th.dataset.col;
    const idx = headers(table).indexOf(th);
    const excluded = filtersOf(table)[col] || new Set();
    // Vērtības no rindām, kas atbilst pārējo kolonnu filtriem (kā Excel)
    const values = sortValues([...new Set(Array.from(table.tBodies[0].rows)
      .filter((tr) => passes(table, tr, idx)).map((tr) => text(tr.cells[idx])))]);
    excluded.forEach((v) => { if (!values.includes(v)) values.push(v); });

    popup = document.createElement("div");
    popup.className = "xf-popup";
    popup.innerHTML = `<input type="search" class="form-control form-control-sm mb-2" placeholder="Meklēt">
      <div class="xf-list"><label class="xf-all"><input type="checkbox"> (Atlasīt visu)</label></div>
      <div class="d-flex gap-2 justify-content-between mt-2">
        <button type="button" class="btn btn-link btn-sm p-0 xf-clear">Notīrīt filtru</button>
        <span class="d-flex gap-2"><button type="button" class="btn btn-success btn-sm xf-ok">Labi</button>
        <button type="button" class="btn btn-outline-secondary btn-sm xf-cancel">Atcelt</button></span></div>`;
    const list = popup.querySelector(".xf-list"), all = popup.querySelector(".xf-all input");
    const search = popup.querySelector("input[type=search]");
    values.forEach((v) => {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = v;
      box.checked = !excluded.has(v);
      label.append(box, " " + (v === "" ? EMPTY : v));
      list.append(label);
    });
    const items = () => Array.from(list.querySelectorAll("label:not(.xf-all)"));
    const visible = () => items().filter((l) => l.style.display !== "none");
    const syncAll = () => {
      const boxes = visible().map((l) => l.firstChild);
      all.checked = boxes.length > 0 && boxes.every((b) => b.checked);
      all.indeterminate = !all.checked && boxes.some((b) => b.checked);
    };
    all.onchange = () => { visible().forEach((l) => { l.firstChild.checked = all.checked; }); syncAll(); };
    list.addEventListener("change", (ev) => { if (ev.target !== all) syncAll(); });
    search.oninput = () => {
      const q = search.value.trim().toLowerCase();
      items().forEach((l) => {
        l.style.display = !q || l.textContent.toLowerCase().includes(q) ? "" : "none";
        if (q) l.firstChild.checked = l.style.display === "";  // meklējot — atzīmētas atrastās
      });
      syncAll();
    };
    syncAll();

    popup.querySelector(".xf-ok").onclick = () => {
      // Meklējot paliek tikai atrastās atzīmētās vērtības (kā Excel)
      const keep = new Set(visible().filter((l) => l.firstChild.checked).map((l) => l.firstChild.value));
      const out = new Set(values.filter((v) => !keep.has(v)));
      if (out.size === values.length && values.length) return;  // nevar paslēpt visu — kā Excel „Labi” neaktīvs
      filtersOf(table)[col] = out;
      close();
      apply(table);
    };
    popup.querySelector(".xf-cancel").onclick = close;
    popup.querySelector(".xf-clear").onclick = () => { delete filtersOf(table)[col]; close(); apply(table); };

    document.body.append(popup);
    const r = btn.getBoundingClientRect();
    const left = Math.min(r.left, window.innerWidth - popup.offsetWidth - 8);
    popup.style.left = `${Math.max(8, left)}px`;
    popup.style.top = `${Math.min(r.bottom + 2, window.innerHeight - popup.offsetHeight - 8)}px`;
    search.focus();
  }

  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".xf-btn");
    if (!btn) {
      if (popup && !popup.contains(ev.target)) close();
      return;
    }
    const again = popup && popup.owner === btn;  // otrs klikšķis uz tās pašas pogas aizver izvēlni
    close();
    if (!again) {
      open(btn);
      popup.owner = btn;
    }
  });
  document.addEventListener("keydown", (ev) => {
    if (!popup) return;
    if (ev.key === "Escape") close();
    if (ev.key === "Enter") popup.querySelector(".xf-ok").click();
  });
  window.addEventListener("resize", close);
  document.addEventListener("scroll", (ev) => { if (popup && !popup.contains(ev.target)) close(); }, true);

  // Ātrā atlase (piem., pogas „Kļūda” virs tabulas): kolonnā col rāda tikai vērtību value; value null — bez filtra
  window.xfShowOnly = function (key, col, value) {
    const table = document.querySelector(`.xf-table[data-key="${CSS.escape(key)}"]`);
    if (!table) return;
    const i = headers(table).findIndex((th) => th.dataset.col === col);
    if (i < 0) return;
    const filters = filtersOf(table);
    if (value === null) {
      delete filters[col];
    } else {
      const all = Array.from(table.tBodies[0].rows).map((tr) => text(tr.cells[i]));
      filters[col] = new Set(all.filter((v) => v !== value));
    }
    apply(table);
  };

  // Pēc Shiny pārzīmēšanas filtri tiek piemēroti no jauna (jaunais HTML ievietots pēc šī notikuma)
  $(document).on("shiny:value", () => setTimeout(() => document.querySelectorAll(".xf-table").forEach(apply), 0));
})();
