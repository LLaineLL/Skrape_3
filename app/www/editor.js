// Koda redaktors (CodeMirror 5) Shiny lapā.
// Python puse sūta ziņu "cm_set" ar {id, text, readOnly}; redaktors tiek izveidots pirmajā reizē.
// "cm_merge" {id, original, text} — divi redaktori blakus: pa kreisi original (tikai lasīšanai),
// pa labi rediģējamais teksts, atšķirības izceltas (addon/merge). "cm_set" atkal atgriež vienu redaktoru.
// "cm_text" {id, text} — aizvieto rediģējamā redaktora tekstu (kreisā puse paliek).
// Rediģējot satura izmaiņas tiek nodotas Shiny ievadei <id>_text.
// Ziņa "cm_mark" {id, line} iekrāso sintakses kļūdas rindu (line=null — noņem).
(function () {
  const editors = {};  // id → rediģējamais (vai vienīgais) redaktors
  const merges = {};   // id → CodeMirror.MergeView, ja redzami divi redaktori
  const OPTIONS = { mode: "python", lineNumbers: true, indentUnit: 4, viewportMargin: Infinity,
                    extraKeys: { Tab: (c) => c.replaceSelection("    ") } };

  function watch(id, cm) {
    cm.on("change", () => Shiny.setInputValue(id + "_text", cm.getValue(), { priority: "deferred" }));
    editors[id] = cm;
    return cm;
  }

  function clear(id) {  // noņem esošo redaktoru (vienu vai abus)
    const el = document.getElementById(id);
    if (el && (merges[id] || editors[id])) el.innerHTML = "";
    delete merges[id];
    delete editors[id];
  }

  function getEditor(id) {
    if (editors[id] && !merges[id]) return editors[id];
    clear(id);
    const el = document.getElementById(id);
    if (!el) return null;
    return watch(id, CodeMirror(el, Object.assign({ readOnly: true }, OPTIONS)));
  }

  // Visi redaktori (arī kreisās puses) — pārzīmēšanai, kad tie kļūst redzami
  function allEditors() {
    const list = Object.values(editors);
    Object.values(merges).forEach((mv) => { if (mv.leftOriginal()) list.push(mv.leftOriginal()); });
    return list;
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

  Shiny.addCustomMessageHandler("cm_merge", function (msg) {
    clear(msg.id);
    const el = document.getElementById(msg.id);
    if (!el) return;
    const heads = document.createElement("div");
    heads.className = "merge-heads";
    heads.innerHTML = '<div>VM versija (pirms labošanas)</div><div>Jaunā versija — var labot</div>';
    const box = document.createElement("div");
    el.append(heads, box);
    // VM fails var būt ar Windows rindu beigām (\r\n), jaunā versija — ar \n; bez izlīdzināšanas
    // salīdzinājums visas rindas uzskatītu par mainītām
    const lf = (s) => (s || "").replace(/\r\n?/g, "\n");
    const mv = CodeMirror.MergeView(box, Object.assign({}, OPTIONS, {
      value: lf(msg.text), origLeft: lf(msg.original), connect: "align",
      highlightDifferences: true, revertButtons: false, collapseIdentical: false,
    }));
    merges[msg.id] = mv;
    const cm = watch(msg.id, mv.editor());
    cm.getWrapperElement().classList.add("cm-editable");
    Shiny.setInputValue(msg.id + "_text", cm.getValue(), { priority: "event" });  // sākuma teksts
    setTimeout(() => allEditors().forEach((c) => c.refresh()), 50);
  });

  Shiny.addCustomMessageHandler("cm_text", function (msg) {
    const cm = editors[msg.id];
    if (cm) cm.setValue(msg.text || "");  // change → <id>_text
  });

  const marked = {};
  Shiny.addCustomMessageHandler("cm_mark", function (msg) {
    const cm = editors[msg.id];  // ne getEditor: tas noņemtu divu redaktoru skatu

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
  document.addEventListener("shown.bs.tab", () => allEditors().forEach((cm) => cm.refresh()));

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

  // Lietotāja vārds: pārlūks atceras iepriekš ievadīto (tikai šajā datorā), lietotne to piedāvā logā
  const USER_KEY = "likmes_lietotajs";
  document.addEventListener("DOMContentLoaded", () => {
    // Vārda logs ir lapas HTML (app.py): iepriekšējo vārdu piedāvā izvēlnē zem lauka
    let saved = "";
    try { saved = localStorage.getItem(USER_KEY) || ""; } catch (e) { /* privātais režīms */ }
    const list = document.getElementById("user_name_list");
    if (saved && list && !list.options.length) list.append(new Option(saved, saved));
    // Shiny šim logam (nav veidots ar modal_show) aizvēršanas apstrādi nepievieno: pēc aizvēršanas
    // to izņem, lai „Mainīt” atvērtu jaunu logu kā parasti
    $("#shiny-modal-wrapper.name-start").on("hidden.bs.modal", function (e) {
      if (e.target.id !== "shiny-modal") return;
      Shiny.unbindAll(this);
      $(this).remove();
    });
  });
  // Aizverot vai pārlādējot cilni, pārlūks jautā, vai tiešām iziet. Jautājuma tekstu nosaka pārlūks
  // (savu tekstu tas neļauj rādīt); jautā tikai, kamēr lietotne darbojas un nav nospiests „Beigt darbu”.
  let leaving = false;
  const running = () => !leaving && !!(window.Shiny && Shiny.shinyapp && Shiny.shinyapp.isConnected());
  window.addEventListener("beforeunload", (ev) => {
    if (!running()) return;
    ev.preventDefault();
    ev.returnValue = "";
  });

  // Pārlūka „Atpakaļ”: beforeunload jautājumu pārlūki šai pogai bieži nerāda, tāpēc vēsturē ir viens
  // starpsolis. „Atpakaļ” to noņem, un lietotne jautā savā logā; „Atcelt” — starpsolis tiek ielikts no jauna.
  // Starpsoli liek tikai pēc lietotāja darbības lapā, citādi pārlūks to izlaiž.
  let trapped = false;
  const trap = () => {
    if (trapped || !running()) return;
    trapped = true;
    history.pushState({ likmes: true }, "");
  };
  document.addEventListener("pointerdown", trap, true);
  document.addEventListener("keydown", trap, true);
  window.addEventListener("popstate", () => {
    if (!trapped || !running()) return;
    trapped = false;
    Shiny.setInputValue("back_pressed", Date.now(), { priority: "event" });
  });
  Shiny.addCustomMessageHandler("back_trap", (_msg) => trap());

  Shiny.addCustomMessageHandler("app_quit", (msg) => {  // „Beigt darbu” vai „Atpakaļ” → „Iziet”
    leaving = true;
    if (msg.back) {  // lietotājs gribēja atpakaļ — uz lapu pirms lietotnes (klikšķis logā varēja ielikt starpsoli)
      history.go(trapped ? -2 : -1);
    }
    document.body.classList.add("app-ended");
    document.body.innerHTML = `<div class="app-ended-box"><h4>Darbs beigts</h4>
      <p>Programma ir aizvērta. Šo pārlūka cilni tagad var aizvērt.</p>
      <a class="btn btn-primary" href="${location.pathname}">Atvērt programmu no jauna</a></div>`;
    window.close();  // izdodas tikai, ja cilni atvēris skripts; citādi paliek paziņojums
  });
  Shiny.addCustomMessageHandler("save_user", (msg) => {
    try { localStorage.setItem(USER_KEY, msg.name); } catch (e) { /* privātais režīms */ }
  });
  document.addEventListener("keydown", (ev) => {  // Enter vārda vai paroles laukā = „Turpināt”
    if (ev.key !== "Enter" || !["user_name", "user_password"].includes(ev.target.id)) return;
    ["user_name", "user_password"].forEach((id) => {  // teksta lauks citādi vērtību nosūta ar aizturi
      const el = document.getElementById(id);
      if (el) Shiny.setInputValue(id, el.value);
    });
    document.getElementById("user_ok")?.click();
  });
  Shiny.addCustomMessageHandler("name_ready", (msg) => {  // savienojums ar serveri ir — laukus var aizpildīt
    document.getElementById("name_loading")?.remove();
    ["user_name", "user_password", "user_ok"].forEach((id) => document.getElementById(id)?.removeAttribute("disabled"));
    const name = document.getElementById("user_name");
    if (name && msg.name) {  // Posit vārds no pieteikšanās — jāievada tikai parole
      name.value = msg.name;
      name.readOnly = true;
    }
    (msg.name ? document.getElementById("user_password") : name)?.focus();
  });

  // Kreisās izvēlnes poga sarkana, kamēr VM kods atšķiras no lietotnes koda
  Shiny.addCustomMessageHandler("code_outdated", (msg) => {
    const link = document.querySelector(`#nav a[data-value="${msg.tab}"]`);
    if (link) link.classList.toggle("nav-outdated", !!msg.outdated);
  });

  // Smilšu pulkstenis pa visu ekrānu: poga ar data-overlay to parāda uzreiz (bez servera). Tas pazūd, kad
  // serveris pabeidz visu darbu (shiny:idle pēc shiny:busy — arī tabulas pārzīmēšanu) vai sūta "busy_done"
  let busySeen = false, busyTimer = null;
  const hideBusy = () => {
    const el = document.getElementById("busy-overlay");
    if (el) el.style.display = "none";
    clearTimeout(busyTimer);
  };
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-overlay]");
    if (!btn) return;
    let el = document.getElementById("busy-overlay");
    if (!el) {
      el = document.createElement("div");
      el.id = "busy-overlay";
      el.setAttribute("role", "status");
      el.innerHTML = '<div class="busy-box"><div class="busy-hourglass" aria-hidden="true">⏳</div>' +
        '<div class="busy-text"></div></div>';
      document.body.appendChild(el);
    }
    el.querySelector(".busy-text").textContent = btn.dataset.overlay;
    el.style.display = "flex";
    // Ja serveris jau strādā (piem., saturs vēl ielādējas aiz vārda loga), jauns shiny:busy nepienāks
    busySeen = document.documentElement.classList.contains("shiny-busy");
    clearTimeout(busyTimer);
    busyTimer = setTimeout(() => { if (!busySeen) hideBusy(); }, 2000);  // serveris neko nedara — neaizsedz ekrānu
  });
  $(document).on("shiny:busy", () => { busySeen = true; });
  $(document).on("shiny:idle", () => { if (busySeen) hideBusy(); });
  Shiny.addCustomMessageHandler("busy_done", (_msg) => hideBusy());  // Shiny prasa tieši vienu argumentu

  // Ielādes smilšu pulkstenis cilnē (data-loading-for="<izvades id> …", tabs/common.py loading) pazūd, kad kāda
  // no izvadēm pirmo reizi saņemta. „Klusā” kļūda nozīmē, ka izvade vēl gaida (piem., cilņu izvēli), — to neņem vērā
  $(document).on("shiny:value shiny:error", (ev) => {
    if (ev.type === "shiny:error" && String(ev.error?.type || "").includes("silent")) return;
    document.querySelectorAll("[data-loading-for]").forEach((el) => {
      if (!el.dataset.loadingFor.split(" ").includes(ev.name)) return;
      if (ev.type === "shiny:value" && ev.value == null && el.dataset.loadingContent) return;
      el.remove();
    });
  });

  // Skripta un MI logs redzams tikai, kad skripts atvērts; kamēr tas atvērts, lapa zem tā neritinās
  Shiny.addCustomMessageHandler("show_area", function (msg) {
    const el = document.getElementById(msg.id);
    if (!el) return;
    const wasHidden = el.style.display === "none";
    el.style.display = msg.show ? "" : "none";
    if (el.classList.contains("script-overlay")) {
      document.body.classList.toggle("script-open", !!msg.show);
      if (msg.show && wasHidden) el.scrollTop = 0;
    }
    if (msg.show && wasHidden) {
      setTimeout(() => allEditors().forEach((cm) => cm.refresh()), 50);  // slēptam redaktoram nav izmēra
    }
  });
})();
