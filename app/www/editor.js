// Koda redaktors (CodeMirror 5) Shiny lapā.
// Python puse sūta ziņu "cm_set" ar {id, text, readOnly}; redaktors tiek izveidots pirmajā reizē.
// Rediģējot satura izmaiņas tiek nodotas Shiny ievadei <id>_text (izmantos 4. posmā).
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

  // Pārslēdzot cilnes, redaktoram jāpārzīmē sevi, citādi tas paliek tukšs
  document.addEventListener("shown.bs.tab", () => Object.values(editors).forEach((cm) => cm.refresh()));
})();
