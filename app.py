"""Native Shiny for Python study interface."""
import re
import json
import tempfile
from pathlib import Path
from datetime import datetime

from shiny import App, reactive, render, ui

from engine import Store
from learning_integration import learning_panel, application_assets


ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / 'config/exam.json').read_text(encoding='utf-8'))
section_names = {
    "all": "All sections",
    "verbal": "Verbal reasoning",
    "numerical": "Numerical reasoning",
    "abstract": "Abstract reasoning",
    "field": "Field-related knowledge",
    "written": "Written communication",
}
origin_names = {
    "official": "Official",
    "unofficial": "Unofficial",
    "synthetic": "Synthetic",
}

def option_content(option, value=None, asset_url=None):
    if isinstance(option, str):
        return option

    label = str(value if value is not None else option.get("id", ""))
    text = option.get("text", "")
    if label in ("A", "B", "C", "D", "E") and text:
        text = re.sub(
            rf"^\s*{re.escape(label)}(?:[.)]|:|[-–—])\s*",
            "",
            text,
            count=1,
        )

    contents = []
    if label in ("A", "B", "C", "D", "E"):
        contents.append(ui.span(label, class_="option-letter"))
    option_contents = []
    if option.get("image"):
        if asset_url is None:
            raise ValueError("An asset URL resolver is required for image options.")
        option_contents.append(
            ui.tags.img(
                src=asset_url(option["image"]),
                alt=option.get("alt", text or label),
                class_="option-image",
            )
        )
    if text:
        option_contents.append(ui.span(text))
    if option_contents:
        contents.append(ui.div(*option_contents, class_="option-content"))
    return ui.div(*contents, class_="option-label")


def question_origin(question):
    origin = question.get("origin")
    if not origin:
        return ui.TagList()
    return ui.p(
        origin_names.get(origin, str(origin).title()),
        class_="question-origin",
    )


def question_context(question, asset_url, read_passage):
    context = []
    if question.get("passage_file"):
        passage_children = [
            ui.card_header(question.get("passage_title", "Shared passage")),
            ui.div(
                read_passage(question["passage_file"]),
                class_="question-passage",
            ),
        ]
        context.append(
            ui.card(
                *passage_children,
                fill=False,
                class_="question-context",
            )
        )
    if question.get("figure"):
        figure_url = asset_url(question["figure"])
        figure_alt = question.get(
            "figure_alt", question.get("figure_caption", "Question figure")
        )
        figure_children = [
            ui.tags.a(
                ui.tags.img(
                    src=figure_url,
                    alt=figure_alt,
                ),
                href=figure_url,
                target="_blank",
                rel="noopener noreferrer",
                aria_label=f"Open full-size image: {figure_alt}",
            )
        ]
        if question.get("figure_caption"):
            figure_children.append(ui.tags.figcaption(question["figure_caption"]))
        context.append(
            ui.tags.figure(*figure_children, class_="question-figure")
        )
    for table in question.get("tables", []):
        table_children = []
        if table.get("caption"):
            table_children.append(ui.tags.caption(table["caption"]))
        table_children.append(
            ui.tags.thead(
                ui.tags.tr(
                    *[
                        ui.tags.th(str(header), scope="col")
                        for header in table["headers"]
                    ]
                )
            )
        )
        table_children.append(
            ui.tags.tbody(
                *[
                    ui.tags.tr(
                        *[ui.tags.td(str(cell)) for cell in row]
                    )
                    for row in table["rows"]
                ]
            )
        )
        context.append(
            ui.div(
                ui.tags.table(
                    {"class": "table table-sm table-bordered question-table"},
                    *table_children,
                ),
                class_="table-responsive question-context",
            )
        )
    return context


def simulation_section_label(section, settings):
    count = settings["count"]
    item = settings.get("item_label", "question")
    item_label = item if count == 1 else item + "s"
    label = (
        f"{section_names[section]} · {count} {item_label} / "
        f"{settings['minutes']} min · score "
        f"{settings['score_min']}–{settings['score_max']}"
    )
    if settings.get("pass_score") is not None:
        label += f" · pass {settings['pass_score']}/{settings['score_max']}"
        if settings.get("ranking_score"):
            label += " · ranking score"
    else:
        group_name = settings.get("pass_group")
        if group_name:
            group = CONFIG["combined_pass_scores"][group_name]
            group_label = " + ".join(
                section_names[name] for name in group["sections"]
            )
            label += (
                f" · combined pass {group['pass_score']}/"
                f"{group['score_max']} ({group_label})"
            )
    if settings.get("assessment") == "manual":
        label += " · manual assessment"
    return label


simulation_sections = {
    section: simulation_section_label(section, settings)
    for section, settings in CONFIG["sections"].items()
}

app_css = """
:root {
  --navy: #18324f;
  --navy-soft: #eaf0f6;
  --ink: #243447;
  --muted: #6b7787;
  --line: #e5eaf0;
  --paper: #ffffff;
  --wash: #f7f9fb;
}
body {
  background: var(--paper);
  color: var(--ink);
  font-family: Inter, "Segoe UI", sans-serif;
}
.navbar {
  background: #fff;
  border-bottom: 1px solid var(--line);
  box-shadow: none;
  padding: .45rem max(1rem, calc((100vw - 1200px) / 2));
}
.navbar-brand {
  color: var(--navy) !important;
  font-weight: 750;
  letter-spacing: -.035em;
}
.navbar-nav .nav-link {
  color: var(--muted);
  font-weight: 550;
  margin: 0 .2rem;
}
.navbar-nav .nav-link.active {
  color: var(--navy);
}
.page-shell {
  margin: 0 auto;
  max-width: 1240px;
  padding: 2.5rem clamp(1rem, 4vw, 3rem) 4rem;
}
.page-heading {
  margin: 0 0 2rem;
  max-width: 720px;
}
.page-heading h1 {
  color: var(--navy);
  font-size: clamp(2rem, 4vw, 3.2rem);
  font-weight: 720;
  letter-spacing: -.055em;
  line-height: 1.1;
  margin: .2rem 0 .85rem;
}
.page-heading p {
  color: var(--muted);
  font-size: 1.05rem;
  line-height: 1.7;
}
.eyebrow {
  color: var(--navy);
  font-size: .75rem;
  font-weight: 700;
  letter-spacing: .12em;
  text-transform: uppercase;
}
.card {
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: 0 8px 28px rgba(24, 50, 79, .045);
  margin-bottom: 1rem;
}
.card-header {
  background: transparent;
  border-bottom: 1px solid var(--line);
  color: var(--navy);
  font-weight: 650;
  padding: 1.1rem 1.25rem;
}
.card-body {
  padding: 1.35rem;
}
.btn-primary {
  background: var(--navy);
  border-color: var(--navy);
}
.btn-primary:hover, .btn-primary:focus {
  background: #244b70;
  border-color: #244b70;
}
.btn-outline-secondary {
  border-color: #d7dfe8;
  color: var(--ink);
}
.form-control:focus, .form-select:focus {
  border-color: #7892ad;
  box-shadow: 0 0 0 .2rem rgba(24, 50, 79, .1);
}
.session-question {
  font-size: 1.25rem;
  line-height: 1.5;
  margin: .4rem 0 1rem;
}
.session-meta, .muted, .form-text {
  color: var(--muted);
}
.question-context {
  margin: .7rem 0;
}
.question-passage {
  color: var(--ink);
  font-family: inherit;
  font-size: 1.02rem;
  line-height: 1.75;
  margin: 0;
  padding: 1rem 1.25rem;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.question-provenance {
  margin: -.25rem 0 .7rem;
}
.question-origin {
  color: var(--muted);
  font-size: .9rem;
  margin: 0;
}
.session-conflict > strong {
  display: block;
  font-size: 1.05rem;
  margin-bottom: .35rem;
}
.question-figure {
  margin: 1rem 0;
  text-align: center;
}
.question-figure a {
  display: block;
}
.question-figure a:focus-visible {
  border-radius: 4px;
  outline: 3px solid #7892ad;
  outline-offset: 3px;
}
.question-figure img {
  height: auto;
  max-height: 48rem;
  max-width: 100%;
  object-fit: contain;
}
.option-label {
  align-items: start;
  display: grid;
  gap: .7rem;
  grid-template-columns: 2rem minmax(0, 1fr);
  line-height: 1.5;
  width: 100%;
}
.option-letter {
  color: var(--navy);
  font-weight: 700;
}
.option-content {
  display: grid;
  gap: .45rem;
  min-width: 0;
}
.option-image {
  display: block;
  height: auto;
  max-height: 14rem;
  max-width: min(100%, 34rem);
  object-fit: contain;
  object-position: left center;
}
.shiny-input-radiogroup .shiny-options-group {
  display: grid;
  gap: .55rem;
}
.shiny-input-radiogroup .radio {
  margin: 0;
}
.shiny-input-radiogroup .radio label {
  align-items: flex-start;
  display: flex;
  gap: .7rem;
  width: 100%;
}
.shiny-input-radiogroup input[type="radio"] {
  flex: 0 0 auto;
  margin: .3rem 0 0;
}
.question-table {
  margin-bottom: 0;
  min-width: 42rem;
  width: 100%;
}
.question-table th, .question-table td {
  padding: .65rem .8rem;
  vertical-align: middle;
}
.question-table caption {
  caption-side: top;
  color: var(--muted);
  font-weight: 600;
  padding: 0 0 .5rem;
}
.question-context.table-responsive {
  margin: .7rem 0;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.feedback {
  background: var(--wash);
  border-radius: 10px;
  color: var(--navy);
  margin-top: 1rem;
  padding: .85rem 1rem;
}
.metric {
  color: var(--navy);
  font-size: 2rem;
  font-weight: 700;
  letter-spacing: -.04em;
}
.metric-label {
  color: var(--muted);
  font-size: .9rem;
}
.resource-link {
  color: var(--navy);
  font-weight: 600;
}
.selection-warning {
  border: 1px solid #d6ab69;
  border-left: 4px solid #a46e21;
  background: #fff8ec;
  border-radius: 8px;
  padding: .8rem 1rem;
  color: #694710;
}
.selection-warning > strong { display: block; margin-bottom: .35rem; }
.selection-warning p { margin: 0; }
@media (max-width: 767px) {
  .page-shell { padding-top: 1.5rem; }
  .navbar { padding-left: .75rem; padding-right: .75rem; }
  .card-body { padding: 1rem; }
  .question-passage { padding: .85rem 1rem; }
  .question-table { min-width: 36rem; }
  .option-image { max-height: 11rem; }
}
"""

countdown_script = """
(() => {
  let interval = null;
  let countdown = null;

  function stop() {
    if (interval !== null) {
      window.clearInterval(interval);
      interval = null;
    }
    countdown = null;
  }

  function renderCountdown() {
    if (!countdown || !countdown.isConnected) {
      stop();
      return;
    }
    const deadline = Number(countdown.dataset.deadline);
    if (!Number.isFinite(deadline)) {
      stop();
      return;
    }
    const remaining = Math.max(0, Math.floor(deadline - Date.now() / 1000));
    const minutes = String(Math.floor(remaining / 60)).padStart(2, "0");
    const seconds = String(remaining % 60).padStart(2, "0");
    countdown.textContent = `${minutes}:${seconds} remaining`;
  }

  function syncCountdown() {
    const next = document.querySelector("#sim_countdown [data-deadline]");
    if (!next) {
      stop();
      return;
    }
    countdown = next;
    renderCountdown();
    if (interval === null) {
      interval = window.setInterval(renderCountdown, 1000);
    }
  }

  function initialize() {
    const output = document.getElementById("sim_countdown");
    if (!output) {
      return;
    }
    new MutationObserver(syncCountdown).observe(output, {childList: true});
    syncCountdown();
  }

  document.addEventListener("DOMContentLoaded", initialize, {once: true});
})();
"""

app_ui = ui.page_navbar(
    learning_panel(),
    ui.nav_panel(
        "Study",
        ui.div(
            ui.div(
                ui.p("YOUR STUDY SPACE", class_="eyebrow"),
                ui.h1("Build knowledge, one question at a time."),
                ui.p(
                    "Work through untimed exercises with immediate feedback. "
                    "Choose foundations or exam-style practice."
                ),
                class_="page-heading",
            ),
            ui.layout_columns(
                ui.card(
                    ui.card_header("Choose a study session"),
                    ui.input_select(
                        "study_mode",
                        "Exercise type",
                        {
                            "learn": "Foundations",
                            "practice": "Exam-style practice",
                        },
                        selected="practice",
                    ),
                    ui.input_select(
                        "study_section",
                        "Subject",
                        section_names,
                    ),
                    ui.output_ui("study_availability"),
                    ui.input_action_button(
                        "study_start", "Start studying", class_="btn-primary"
                    ),
                    ui.p(
                        "Progress is isolated to this session and resets when you leave.",
                        class_="form-text",
                    ),
                    fill=False,
                ),
                ui.card(
                    ui.card_header("Study session"),
                    ui.output_ui("study_session"),
                    ui.output_ui("study_feedback"),
                    fill=False,
                ),
                col_widths=(4, 8),
            ),
            class_="page-shell",
        ),
    ),
    ui.nav_panel(
        "Simulate",
        ui.div(
            ui.div(
                ui.p("EXAM CONDITIONS", class_="eyebrow"),
                ui.h1("Practice the pace of the real thing."),
                ui.p(
                    "Complete a timed section without correctness feedback. "
                    "Your answers and explanations appear after you finish."
                ),
                class_="page-heading",
            ),
            ui.layout_columns(
                ui.card(
                    ui.card_header("Set up a simulation"),
                    ui.input_select(
                        "sim_section",
                        "Exam section",
                        simulation_sections,
                    ),
                    ui.input_select(
                        "sim_policy",
                        "Question selection",
                        {
                            "prioritize_unseen": (
                                "Prioritize unseen, reuse answered if needed"
                            ),
                            "unseen_only": "Unseen only",
                            "all": "All questions",
                        },
                        selected="prioritize_unseen",
                    ),
                    ui.output_ui("sim_availability"),
                    ui.input_action_button(
                        "sim_start", "Start simulation", class_="btn-primary"
                    ),
                    ui.p(
                        "Simulation question counts and time limits follow the "
                        "configured exam section.",
                        class_="form-text",
                    ),
                    fill=False,
                ),
                ui.card(
                    ui.card_header("Simulation"),
                    ui.output_ui("sim_countdown"),
                    ui.output_ui("sim_session"),
                    ui.output_ui("sim_feedback"),
                    fill=False,
                ),
                col_widths=(4, 8),
            ),
            class_="page-shell",
        ),
    ),
    ui.nav_panel(
        "Dashboard",
        ui.div(
            ui.div(
                ui.p("YOUR PROGRESS", class_="eyebrow"),
                ui.h1("A clear view of your study history."),
                ui.p("Your results for this browser session."),
                class_="page-heading",
            ),
            ui.output_ui("dashboard_content"),
            class_="page-shell",
        ),
    ),
    ui.nav_panel(
        "Settings",
        ui.div(
            ui.div(
                ui.p("SESSION SETTINGS", class_="eyebrow"),
                ui.h1("Question bank and performance history."),
                ui.p(
                    "Review the loaded question bank or reset saved study and "
                    "simulation history."
                ),
                class_="page-heading",
            ),
            ui.output_ui("settings_content"),
            ui.card(
                ui.card_header("Reset performance history"),
                ui.p(
                    "This removes saved answers and all sessions. Questions, "
                    "metadata, and question assets are preserved."
                ),
                ui.input_action_button(
                    "settings_reset",
                    "Reset performance history",
                    class_="btn-outline-danger",
                ),
                ui.output_ui("settings_feedback"),
                fill=False,
            ),
            class_="page-shell",
        ),
    ),
    ui.nav_panel(
        "About",
        ui.div(
            ui.h1("Practice. Simulate. Improve."),
            ui.p("ExamPrep is an independent portfolio demonstration with synthetic practice questions, not an official examination service."),
            ui.p("Short simulations demonstrate the exam experience; results are temporary and private to your browser session."),
            ui.p("Foundation and exam-style records reuse the same demonstration exercises. Unseen status is tracked by question record within your session."),
            ui.tags.a("Source code and documentation", href="https://github.com/caiocvelasco/exam-prep", target="_blank", rel="noopener noreferrer"),
            class_="page-shell",
        ),
    ),
    title=ui.span("ExamPrep"),
    id="main_navigation",
    selected="Study",
    header=ui.TagList(
        ui.tags.style(app_css),
        ui.tags.script(countdown_script),
    ),
    window_title="ExamPrep",
)


def server(input, _output, _session):
    workspace = tempfile.TemporaryDirectory(prefix='examprep-')
    try:
        store = Store(home=workspace.name)
    except Exception:
        workspace.cleanup()
        raise
    _session.on_ended(workspace.cleanup)
    revision = reactive.Value(0)
    feedback = reactive.Value("")
    session_id = reactive.Value(store.active())
    position = reactive.Value(0)

    def refresh():
        revision.set(revision.get() + 1)

    def answer_input_id(current, simulated):
        prefix = "sim" if simulated else "study"
        return f"{prefix}_answer_{current['id'].replace('-', '')}_{position.get()}"

    @reactive.calc
    def current_session():
        revision.get()
        sid = session_id.get()
        return store.session(sid) if sid else None

    def active_session_conflict(requested_mode, fallback):
        sid = store.active()
        current = store.session(sid) if sid else None
        if not current or current["status"] != "active":
            return fallback

        section = section_names.get(current["section"], current["section"])
        if current["mode"] == "mock":
            target = (
                "another simulation"
                if requested_mode == "mock"
                else "a Study session"
            )
            return ui.div(
                ui.strong("You have an active Simulation."),
                ui.p(
                    "Your ",
                    section,
                    " simulation is still running. Return to the ",
                    ui.strong("Simulate"),
                    " tab and click ",
                    ui.strong("Submit simulation"),
                    " before starting ",
                    target,
                    ".",
                ),
                ui.p(ui.strong("Your examination countdown continues to run.")),
                class_="feedback session-conflict",
            )

        study_type = {
            "learn": "Foundations",
            "practice": "Exam-style practice",
        }.get(current["mode"], "Study")
        target = (
            "a simulation"
            if requested_mode == "mock"
            else "another Study session"
        )
        session_description = (
            f"study session across all sections ({study_type})"
            if current["section"] == "all"
            else f"{section} study session ({study_type})"
        )
        return ui.div(
            ui.strong("You have an active Study session."),
            ui.p(
                "Your ",
                session_description,
                " is still open. Return to the ",
                ui.strong("Study"),
                " tab and click ",
                ui.strong("Finish session"),
                " before starting ",
                target,
                ".",
            ),
            class_="feedback session-conflict",
        )

    def set_start_error(exc, requested_mode):
        message = str(exc)
        if message == "Finish the current session before starting another.":
            feedback.set(active_session_conflict(requested_mode, message))
        else:
            feedback.set(message)

    @reactive.effect
    @reactive.event(input.settings_reset)
    def show_reset_confirmation():
        feedback.set("")
        ui.modal_show(
            ui.modal(
                ui.p(
                    "All saved answers and study and simulation sessions will be "
                    "deleted from this database."
                ),
                ui.p(
                    "Only your temporary session history will be deleted. "
                    "Questions and assets will be preserved."
                ),
                title="Reset performance history?",
                footer=ui.TagList(
                    ui.modal_button("Cancel"),
                    ui.input_action_button(
                        "settings_reset_confirm",
                        "Reset performance history",
                        class_="btn-danger",
                    ),
                ),
                easy_close=False,
            )
        )

    @reactive.effect
    @reactive.event(input.settings_reset_confirm)
    def reset_performance_history():
        try:
            store.reset_performance_history()
        except ValueError as exc:
            feedback.set(str(exc))
            ui.modal_remove()
            return
        except (OSError, RuntimeError) as exc:
            feedback.set(f"Reset failed: {exc}")
            ui.modal_remove()
            return

        session_id.set(None)
        position.set(0)
        refresh()
        feedback.set("Your performance history was reset. The question bank is unchanged.")
        ui.modal_remove()

    @reactive.effect
    def expire_simulation():
        current = current_session()
        if not (
            current
            and current["mode"] == "mock"
            and current["status"] == "active"
        ):
            return
        reactive.invalidate_later(1)
        remaining = store.remaining(current["id"])
        if remaining is not None and remaining <= 1:
            save_current_answer(simulated=True, refresh_view=False)
            current = store.session(current["id"])
        if current and current["status"] == "active" and store.expire(current["id"]):
            feedback.set(
                "Time expired. Responses saved before expiry are retained; "
                "unsaved responses are marked unanswered."
            )
            refresh()

    @reactive.effect
    @reactive.event(input.study_start)
    def start_study():
        feedback.set("")
        try:
            sid = store.start(input.study_mode(), input.study_section())
        except ValueError as exc:
            set_start_error(exc, "study")
            return
        session_id.set(sid)
        position.set(0)
        feedback.set("")
        refresh()

    @reactive.effect
    @reactive.event(input.sim_start)
    def start_simulation():
        feedback.set("")
        try:
            sid = store.start(
                "mock", input.sim_section(), input.sim_policy()
            )
        except ValueError as exc:
            set_start_error(exc, "mock")
            return
        session_id.set(sid)
        position.set(0)
        feedback.set("")
        refresh()

    def save_current_answer(
        simulated, refresh_view=True, require_response=False
    ):
        current = current_session()
        if not current or current["status"] != "active":
            return False
        question = current["items"][position.get()]
        saved = store.response(current["id"], question["id"])
        answer_id = answer_input_id(current, simulated)
        value = getattr(input, answer_id)()
        if value is None or not str(value).strip():
            if require_response and not saved:
                feedback.set("Select or enter a response before saving.")
                return False
            return True
        value = str(value).strip()
        if saved and saved["response"] == value:
            return True
        try:
            result = store.save(
                current["id"], question["id"], value
            )
        except ValueError as exc:
            latest = store.session(current["id"])
            if latest and latest["status"] == "expired":
                feedback.set(
                    "Time expired. Responses saved before expiry are retained; "
                    "unsaved responses are marked unanswered."
                )
                refresh()
            else:
                feedback.set(str(exc))
            return False
        if simulated:
            feedback.set(
                "Response saved. Results are available when the simulation ends."
            )
        elif result is None:
            feedback.set("Response saved. Review this written answer yourself.")
        else:
            explanation = question.get("explanation") or ""
            feedback.set(
                ("Correct. " if result else "Not quite. ") + explanation
            )
        if refresh_view:
            refresh()
        return True

    @reactive.effect
    @reactive.event(input.study_submit)
    def submit_study_answer():
        save_current_answer(simulated=False, require_response=True)

    @reactive.effect
    @reactive.event(input.study_previous)
    def previous_study_question():
        if not save_current_answer(simulated=False, refresh_view=False):
            return
        position.set(max(0, position.get() - 1))
        feedback.set("")
        refresh()

    @reactive.effect
    @reactive.event(input.study_next)
    def next_study_question():
        current = current_session()
        if current and save_current_answer(simulated=False, refresh_view=False):
            position.set(min(position.get() + 1, len(current["items"]) - 1))
            feedback.set("")
            refresh()

    @reactive.effect
    @reactive.event(input.sim_previous)
    def previous_simulation_question():
        if not save_current_answer(simulated=True, refresh_view=False):
            return
        position.set(max(0, position.get() - 1))
        feedback.set("")
        refresh()

    @reactive.effect
    @reactive.event(input.sim_next)
    def next_simulation_question():
        current = current_session()
        if current and save_current_answer(simulated=True, refresh_view=False):
            if position.get() == len(current["items"]) - 1:
                complete_simulation(current["id"])
                return
            position.set(position.get() + 1)
            feedback.set("")
            refresh()

    def complete_simulation(sid):
        store.finish(sid)
        current = store.session(sid)
        if current and current["status"] == "expired":
            feedback.set(
                "Time expired. Responses saved before expiry are retained; "
                "unsaved responses are marked unanswered."
            )
        else:
            feedback.set("Simulation submitted. Your review is ready.")
        refresh()

    @reactive.effect
    @reactive.event(input.study_finish)
    def finish_study():
        sid = session_id.get()
        if sid and save_current_answer(simulated=False, refresh_view=False):
            store.finish(sid)
            feedback.set("Study session completed.")
            refresh()

    @reactive.effect
    @reactive.event(input.sim_finish)
    def finish_simulation():
        sid = session_id.get()
        if sid and save_current_answer(simulated=True, refresh_view=False):
            complete_simulation(sid)

    def render_option(option):
        return option_content(
            option,
            option.get("id") if isinstance(option, dict) else None,
            store.asset_url,
        )

    def response_display(question, response):
        if response is None:
            return "Unanswered"
        if question["type"] == "mcq":
            for option in question["options"]:
                value = option if isinstance(option, str) else option["id"]
                if value == response:
                    return option_content(option, value, store.asset_url)
        return str(response)

    def answer_control(question, current):
        saved = store.response(current["id"], question["id"])
        value = saved["response"] if saved else ""
        answer_id = answer_input_id(current, current["mode"] == "mock")
        if question["type"] == "mcq":
            choices = {
                option if isinstance(option, str) else option["id"]: render_option(option)
                for option in question["options"]
            }
            return ui.input_radio_buttons(
                answer_id,
                "Your answer",
                choices,
                selected=value,
            )
        if question["type"] == "text":
            return ui.input_text_area(
                answer_id, "Your answer", value=value, rows=6
            )
        return ui.input_text(answer_id, "Your answer", value=value)

    def session_card(current, simulated):
        if not current or (current["mode"] == "mock") != simulated:
            return ui.div(
                "No active session. Choose your options to get started.",
                class_="muted",
            )

        if simulated and current["status"] != "active":
            return simulation_review(current)

        questions = current["items"]
        index = min(position.get(), len(questions) - 1)
        question = questions[index]
        saved = store.response(current["id"], question["id"])
        children = []
        meta = f"Question {index + 1} of {len(questions)}"
        if not simulated:
            meta += (
                " · Foundations"
                if current["mode"] == "learn"
                else " · Exam-style practice"
            )
        children.append(ui.p(meta, class_="session-meta"))
        if not simulated:
            children.extend(
                [
                    ui.p(
                        question["section"].title() + " · " + question["topic"],
                        class_="eyebrow",
                    ),
                    question_origin(question),
                ]
            )
        children.extend(
            [
                *question_context(
                    question, store.asset_url, store.read_passage
                ),
                ui.h3(question["stem"], class_="session-question"),
                answer_control(question, current),
            ]
        )
        if current["status"] == "active":
            next_label = "Next"
            if simulated:
                next_label = (
                    "Save & Submit"
                    if index == len(questions) - 1
                    else "Save & Next"
                )
            controls = [
                ui.input_action_button(
                    "sim_previous" if simulated else "study_previous",
                    "Previous",
                    class_="btn-outline-secondary",
                ),
                ui.input_action_button(
                    "sim_next" if simulated else "study_next",
                    next_label,
                    class_="btn-outline-secondary",
                ),
            ]
            if not simulated:
                controls.append(
                    ui.input_action_button(
                        "study_submit",
                        "Save answer",
                        class_="btn-primary",
                    )
                )
            controls.append(
                ui.input_action_button(
                    "sim_finish" if simulated else "study_finish",
                    "Submit simulation" if simulated else "Finish session",
                    class_="btn-outline-secondary",
                )
            )
            children.append(
                ui.div(
                    *controls,
                    class_="d-flex flex-wrap gap-2 mt-3",
                )
            )
        else:
            answer = question.get("answer")
            children.extend(
                [
                    ui.div(
                        ui.strong("Your response: "),
                        response_display(
                            question, saved["response"] if saved else None
                        ),
                    ),
                    ui.div(
                        ui.strong("Answer: "),
                        response_display(question, answer)
                        if answer is not None
                        else "Manual review",
                    ),
                    ui.p(question.get("explanation") or ""),
                ]
            )
        return ui.TagList(*children)

    def simulation_review(current):
        reviews = []
        for index, question in enumerate(current["items"], start=1):
            saved = store.response(current["id"], question["id"])
            answer = question.get("answer")
            reviews.append(
                ui.card(
                    ui.p(
                        f"Question {index} · {question['section'].title()} / "
                        f"{question['topic']}",
                        class_="eyebrow",
                    ),
                    question_origin(question),
                    *question_context(
                        question, store.asset_url, store.read_passage
                    ),
                    ui.h3(question["stem"], class_="session-question"),
                    ui.div(
                        ui.strong("Your response: "),
                        response_display(
                            question, saved["response"] if saved else None
                        ),
                    ),
                    ui.div(
                        ui.strong("Answer: "),
                        response_display(question, answer)
                        if answer is not None
                        else "Manual review",
                    ),
                    ui.p(question.get("explanation") or ""),
                    fill=False,
                )
            )
        correct, total = store.mock_score(current["id"])
        score = (
            f"{correct} of {total} objective questions correct."
            if total
            else "No automatically graded answers in this simulation."
        )
        return ui.TagList(
            ui.div(
                ui.h3("Simulation complete"),
                ui.p(score, class_="muted"),
                class_="feedback",
            ),
            *reviews,
        )

    @render.ui
    def study_availability():
        revision.get()
        mode, section = input.study_mode(), input.study_section()
        counts = store.study_question_counts(mode, section)
        if not counts["available"]:
            other = "practice" if mode == "learn" else "learn"
            alternate = store.study_question_counts(other, section)["available"]
            suggestion = ("Try Exam-style practice." if other == "practice"
                          else "Try Foundations.") if alternate else "Choose another subject."
            return ui.div(ui.strong("No questions available"),
                ui.p("No synthetic exercises for this selection. " + suggestion),
                class_="selection-warning", role="status")
        return ui.p(
            f"Available: {counts['available']} · Unseen: {counts['unseen']}. "
            "Unseen first, then previous errors, then review.", class_="form-text")

    @render.ui
    def study_session():
        return session_card(current_session(), simulated=False)

    def feedback_output():
        message = feedback.get()
        if message is None or message == "":
            return ui.TagList()
        return (
            ui.p(message, class_="feedback")
            if isinstance(message, str)
            else message
        )

    @render.ui
    def study_feedback():
        return feedback_output()

    @render.ui
    def sim_countdown():
        current = current_session()
        if (
            not current
            or current["mode"] != "mock"
            or current["status"] != "active"
        ):
            return ui.TagList()
        return ui.tags.span(
            {"data-deadline": current["deadline"]},
            class_="session-meta",
        )

    @render.ui
    def sim_availability():
        revision.get()
        counts = store.simulation_question_counts(input.sim_section())
        return ui.p(
            f"Available questions: {counts['available']} · "
            f"Unseen: {counts['unseen']}.",
            class_="form-text",
        )

    @render.ui
    def sim_session():
        return session_card(current_session(), simulated=True)

    @render.ui
    def sim_feedback():
        return feedback_output()

    @render.ui
    def settings_feedback():
        return feedback_output()

    @render.ui
    def settings_content():
        revision.get()
        summary = store.question_bank_summary()

        def count_list(counts, category, format_label):
            if not counts:
                return ui.p(f"No questions by {category} yet.", class_="muted")
            return ui.tags.ul(
                *[
                    ui.tags.li(f"{format_label(name)}: {count}")
                    for name, count in counts.items()
                ]
            )

        return ui.layout_columns(
            ui.card(
                ui.div(str(summary["total"]), class_="metric"),
                ui.div("Total questions", class_="metric-label"),
                fill=False,
            ),
            ui.card(
                ui.card_header("Questions by origin"),
                count_list(
                    summary["by_origin"],
                    "origin",
                    lambda origin: origin_names[origin],
                ),
                fill=False,
            ),
            ui.card(
                ui.card_header("Questions by section"),
                count_list(
                    summary["by_section"],
                    "section",
                    lambda section: section_names.get(
                        section, section.title()
                    ),
                ),
                fill=False,
            ),
            col_widths=(4, 4, 4),
        )

    @render.ui
    def dashboard_content():
        revision.get()
        metrics = store.metrics()
        rows = {section: (count, accuracy) for section, count, accuracy in store.by_section()}
        coverage = {section: (total, unique) for section, total, unique in store.study_coverage()}
        performance = (
            ui.tags.table({"class": "table align-middle"},
                ui.tags.thead(ui.tags.tr(
                    ui.tags.th("Section"), ui.tags.th("Study attempts"),
                    ui.tags.th("Attempt accuracy"), ui.tags.th("Unique studied / bank"))),
                ui.tags.tbody(*[
                    ui.tags.tr(ui.tags.td(section_names.get(section, section)),
                        ui.tags.td(rows.get(section, (0, None))[0]),
                        ui.tags.td(f"{rows[section][1]:.0%}"
                            if section in rows and rows[section][1] is not None else "—"),
                        ui.tags.td(f"{unique}/{total} ({unique/total:.0%})" if total else "0/0"))
                    for section, (total, unique) in coverage.items()
                ]))
            if coverage else ui.p("No questions in the bank.", class_="muted")
        )
        results = store.simulation_results()
        latest_by_section = {}
        best_by_section = {}
        for result in results:
            section = result["section"]
            latest_by_section.setdefault(section, result)
            if result["score"] is not None and not result["manual_assessment"]:
                previous = best_by_section.get(section)
                if previous is None or result["score"] > previous["score"]:
                    best_by_section[section] = result

        def score_label(result):
            if result is None:
                return "—"
            if result["total"] == 0:
                return "Manual assessment"
            points = (
                f"{result['score']:g}/{result['score_max']:g} points"
                if result["score"] is not None
                else "unscored"
            )
            return f"{result['correct']}/{result['total']} objective ({points})"

        simulation_rows = []
        for section in CONFIG["sections"]:
            latest = latest_by_section.get(section)
            best = best_by_section.get(section)
            if latest is None:
                result_status = "—"
            elif latest["manual_assessment"]:
                result_status = "Manual assessment"
            elif latest["passed"] is None:
                result_status = "—"
            else:
                result_status = "Pass" if latest["passed"] else "Below pass mark"
            if CONFIG["sections"][section].get("pass_group"):
                result_status = "Combined threshold"
            simulation_rows.append(
                ui.tags.tr(
                    ui.tags.td(section_names.get(section, section)),
                    ui.tags.td(score_label(latest)),
                    ui.tags.td(score_label(best)),
                    ui.tags.td(result_status),
                )
            )

        combined_results = []
        for group in CONFIG.get("combined_pass_scores", {}).values():
            members = [
                latest_by_section.get(section) for section in group["sections"]
            ]
            if any(
                result is None
                or result["score"] is None
                or result["manual_assessment"]
                for result in members
            ):
                combined_results.append(
                    ui.p(
                        "Combined numerical and abstract reasoning: complete "
                        "both sections to see the combined pass result.",
                        class_="muted",
                    )
                )
                continue
            score = sum(result["score"] for result in members)
            passed = score >= group["pass_score"]
            combined_results.append(
                ui.p(
                    "Latest combined numerical and abstract reasoning: "
                    f"{score:g}/{group['score_max']:g} points — "
                    f"{'Pass' if passed else 'Below pass mark'} "
                    f"(threshold {group['pass_score']}/{group['score_max']})."
                )
            )
        if not results:
            simulation_performance = ui.p(
                "Completed simulation results will appear here.",
                class_="muted",
            )
            simulation_history = ui.p(
                "Completed simulations will appear here.", class_="muted"
            )
        else:
            simulation_performance = ui.TagList(
                ui.tags.table(
                    {"class": "table align-middle"},
                    ui.tags.thead(
                        ui.tags.tr(
                            ui.tags.th("Section"),
                            ui.tags.th("Latest score"),
                            ui.tags.th("Best score"),
                            ui.tags.th("Passing status"),
                        )
                    ),
                    ui.tags.tbody(*simulation_rows),
                ),
                *combined_results,
            )
            history_rows = []
            for result in results[:10]:
                completed = (
                    "Submitted"
                    if result["status"] == "finished"
                    else "Time expired"
                )
                if result["manual_assessment"]:
                    completed += " · Manual assessment required"
                elif result["passed"] is not None:
                    completed += (
                        " · Pass" if result["passed"] else " · Below pass mark"
                    )
                history_rows.append(
                    ui.tags.tr(
                        ui.tags.td(
                            datetime.fromtimestamp(result["started"]).strftime(
                                "%Y-%m-%d"
                            )
                        ),
                        ui.tags.td(
                            section_names.get(result["section"], result["section"])
                        ),
                        ui.tags.td(score_label(result)),
                        ui.tags.td(completed),
                    )
                )
            simulation_history = ui.tags.table(
                {"class": "table align-middle"},
                ui.tags.thead(
                    ui.tags.tr(
                        ui.tags.th("Date"),
                        ui.tags.th("Section"),
                        ui.tags.th("Score"),
                        ui.tags.th("Completion status"),
                    )
                ),
                ui.tags.tbody(*history_rows),
            )
        return ui.TagList(
            ui.layout_columns(
                ui.card(
                    ui.div(str(metrics["attempts"]), class_="metric"),
                    ui.div("Saved answers", class_="metric-label"),
                    fill=False,
                ),
                ui.card(
                    ui.div(str(metrics["study_sessions"]), class_="metric"),
                    ui.div("Study sessions", class_="metric-label"),
                    fill=False,
                ),
                ui.card(
                    ui.div(str(metrics["completed_simulations"]), class_="metric"),
                    ui.div("Completed simulations", class_="metric-label"),
                    fill=False,
                ),
                col_widths=(4, 4, 4),
            ),
            ui.card(
                ui.card_header("Study performance · learn and practice"),
                performance,
                fill=False,
            ),
            ui.card(
                ui.card_header("Simulation performance"),
                simulation_performance,
                fill=False,
            ),
            ui.card(
                ui.card_header("Recent simulation history"),
                simulation_history,
                fill=False,
            ),
            ui.p("Results reset when this browser session ends.", class_="muted"),
        )


app = App(
    app_ui,
    server,
    static_assets=application_assets({}),
)
