"""MI noteikumu kartīte cilnē „Mainīt iestatījumus”: viens modulis abiem noteikumu failiem.

config/mi_noteikumi.md (skriptu labošana) un config/analitikas_noteikumi.md (analītika) — VM, ar Git vēsturi,
kontrolsummas pārbaudi un rezerves kopiju. Ja VM faila nav — noklusējuma noteikumi.
"""
from typing import Callable

from shiny import module, reactive, render, ui

import mi_rules
from sync.vm import VMError
from vm_files import ConflictError
from .common import Ctx, call, loading, show_backup


@module.ui
def card_ui(title: str, description: str, placeholder: str):
    return ui.card(
        ui.card_header(title),
        ui.p(description, class_="status-muted"),
        loading("Ielādē noteikumus no VM…", module.resolve_id("rules_editor")),
        ui.output_ui("rules_info"),
        ui.output_ui("rules_editor"),
        ui.input_text("rules_msg", "Izmaiņu apraksts (commit)", width="100%", placeholder=placeholder),
        ui.div(ui.input_action_button("rules_save", "Saglabāt VM", class_="btn-primary busy-btn",
                                      **{"data-busy": "Saglabā…"}),
               ui.input_action_button("rules_cancel", "Atcelt izmaiņas", class_="btn-outline-secondary"),
               ui.input_action_button("rules_default", "Atjaunot noklusējumu", class_="btn-outline-secondary ms-auto"),
               class_="d-flex gap-2"))


@module.server
def card_server(input, output, session, ctx: Ctx, path: str, default: str, label: str,
                on_saved: Callable[[], None]):
    """label — commit apraksta sākums un paziņojumu teksts, piem., „MI noteikumi”."""
    loaded = reactive.Value(0)  # nolasa noteikumus no VM no jauna

    @reactive.calc
    def rules():
        """(teksts, kontrolsumma vai None) no VM."""
        loaded()
        ctx.refresh()
        return call(mi_rules.read_rules, ctx.vm, path, default) if ctx.vm else None

    @render.ui
    def rules_info():
        found = rules()
        if found is None:
            return ui.p("Noteikumus neizdevās nolasīt no VM — MI izmanto noklusējuma noteikumus.",
                        class_="status-error")
        where = (f"VM failā {path}" if found[1] is not None else
                 f"noklusējuma noteikumi (VM faila {path} vēl nav — tas tiks izveidots, saglabājot)")
        try:
            dirty = input.rules_text() is not None and input.rules_text() != found[0]
        except Exception:  # redaktors vēl nav parādīts
            dirty = False
        return ui.div(
            ui.p("Avots: ", where, ". Izmaiņas darbojas jaunā MI sarunā — pēc saglabāšanas pārlādē lapu.",
                 class_="small mb-1"),
            ui.p("Ir nesaglabātas izmaiņas.", class_="status-error small mb-1") if dirty else None)

    @render.ui
    def rules_editor():
        found = rules()
        return ui.input_text_area("rules_text", None, value=found[0] if found else default,
                                  rows=20, width="100%", resize="vertical", spellcheck="false",
                                  autoresize=False).add_class("rules-editor")

    @reactive.effect
    @reactive.event(input.rules_cancel)
    def _cancel():
        loaded.set(loaded() + 1)

    @reactive.effect
    @reactive.event(input.rules_default)
    def _default():
        ui.update_text_area("rules_text", value=default)
        ui.notification_show("Ievietoti noklusējuma noteikumi — lai tie darbotos, spied „Saglabāt VM”",
                             type="message")

    @reactive.effect
    @reactive.event(input.rules_save)
    def _save():
        found, text = rules(), input.rules_text() or ""
        if not ctx.vm or found is None:
            return
        if text == found[0] and found[1] is not None:
            ui.notification_show("Izmaiņu nav", type="message")
            return
        message = input.rules_msg().strip() or f"mainīti {label}"
        try:
            result = mi_rules.save_rules(ctx.vm, text, found[1], ctx.user(), f"{label}: {message}", path)
        except ConflictError:
            ui.notification_show("Noteikumus kopš nolasīšanas VM ir mainījis cits lietotājs — saglabāšana atteikta. "
                                 "Nokopē savu tekstu, spied „Atcelt izmaiņas” un salīdzini.", type="error",
                                 duration=None)
            return
        except (ValueError, VMError, OSError) as e:
            ui.notification_show(str(e), type="error", duration=12)
            return
        ui.notification_show(f"{label} saglabāti VM" + (f" (commit {result.commit})" if result.commit else "")
                             + ". Pārlādē lapu, lai MI sāktu jaunu sarunu ar tiem.", type="message", duration=12)
        show_backup(result.backup)
        on_saved()
        ui.update_text("rules_msg", value="")
        loaded.set(loaded() + 1)
