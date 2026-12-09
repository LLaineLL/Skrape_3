// Koda redaktors (CodeMirror 5) Shiny lapā.
// Python puse sūta ziņu "cm_set" ar {id, text, readOnly}; redaktors tiek izveidots pirmajā reizē.
// Rediģējot satura izmaiņas tiek nodotas Shiny ievadei <id>_text.
// Ziņa "cm_mark" {id, line} iekrāso sintakses kļūdas rindu (line=null — noņem).
(function () {
  const editors = {};

  function getEditor(id) {
    if (editors[id]) return editors[id];
    const el = document.getElementById(id);
    if (!el) return null;
    const cm = CodeMirror(el, {
      mode: "python", lineNumbers: true, indentUnit: 4, readOnly: true,
      viewportMargin: Infinity, extraKeys: { Tab: (c) => c.replaceSelection("    ") },
    });
    cm.on("change", () => Shiny.setInputValue(id + "_text", cm.getValue(), { priority: "deferred" }));
    editors[id] = cm;
    return cm;
  }

  Shiny.addCustomMessageHandler("cm_set", function (msg) {
    const cm = getEditor(msg.id);
    if (!cm) return;
    cm.setValue(msg.text || "");
    cm.setOption("readOnly", msg.readOnly !== false);
    cm.getWrapperElement().classList.toggle("cm-editable", msg.readOnly === false);
    cm.clearHistory();
    setTimeout(() => cm.refresh(), 50);  // ja redaktors bija paslēptā cilnē
  });

  const marked = {};
  Shiny.addCustomMessageHandler("cm_mark", function (msg) {
    const cm = getEditor(msg.id);
    if (!cm) return;
    if (marked[msg.id]) cm.removeLineClass(marked[msg.id], "background", "cm-error-line");
    marked[msg.id] = null;
    if (msg.line) {
      marked[msg.id] = cm.addLineClass(msg.line - 1, "background", "cm-error-line");
      cm.scrollIntoView({ line: msg.line - 1, ch: 0 }, 100);
      cm.setCursor({ line: msg.line - 1, ch: 0 });
    }
  });

  // Pārslēdzot cilnes, redaktoram jāpārzīmē sevi, citādi tas paliek tukšs
  document.addEventListener("shown.bs.tab", () => Object.values(editors).forEach((cm) => cm.refresh()));

  // Ilgām darbībām (nosūtīšana, palaišana) poga rāda smilšu pulksteni, līdz serveris beidz darbu
  document.addEventListener("click", function (ev) {
    const btn = ev.target.closest(".busy-btn");
    if (!btn || btn.classList.contains("is-busy")) return;
    const html = btn.innerHTML;
    const restore = () => { btn.innerHTML = html; btn.classList.remove("is-busy"); btn.disabled = false; };
    setTimeout(() => {  // pēc tam, kad Shiny klikšķi jau nosūtījis
      btn.classList.add("is-busy");
      btn.disabled = true;
      btn.innerHTML = '<span class="hourglass">⏳</span> ' + (btn.dataset.busy || "Notiek…");
      $(document).one("shiny:busy", () => $(document).one("shiny:idle", restore));
      setTimeout(restore, 180000);
    }, 0);
  });

  // Ja logs aizvērts un uzreiz atvērts nākamais, Bootstrap atstāj lapai overflow:hidden —
  // lapu vairs nevar ritināt. Kad aizvērts pēdējais logs, ritināšanu atjauno.
  function unlockScroll() {
    if (document.querySelector(".modal")) return;  // logs vēl atvērts
    const body = document.body;
    if (body.style.overflow === "hidden") body.style.removeProperty("overflow");
    if (body.style.paddingRight) body.style.removeProperty("padding-right");
    if (body.classList.contains("modal-open")) body.classList.remove("modal-open");
    document.querySelectorAll(".modal-backdrop").forEach((el) => el.remove());
  }
  // editor.js ielādējas <head>, kad body vēl nav
  document.addEventListener("DOMContentLoaded", () =>
    new MutationObserver(() => setTimeout(unlockScroll, 400))
      .observe(document.body, { attributes: true, attributeFilter: ["style", "class"], childList: true }));

  // Skripta apgabals zem tabulas redzams tikai, kad skripts atvērts; parādot — ritina līdz tam
  Shiny.addCustomMessageHandler("show_area", function (msg) {
    const el = document.getElementById(msg.id);
    if (!el) return;
    const wasHidden = el.style.display === "none";
    el.style.display = msg.show ? "" : "none";
    if (msg.show && wasHidden) {
      setTimeout(() => {
        Object.values(editors).forEach((cm) => cm.refresh());
        el.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 50);
    }
  });
})();
