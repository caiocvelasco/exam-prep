"""Native Shiny for Python study interface."""
import re
import json
import tempfile
from pathlib import Path

from shiny import App, reactive, render, ui

from engine import Store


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

SOURCE_REFERENCE_FIELDS = (
    ("source_id", "Source ID"),
    ("source_page", "Source page"),
    ("source_question", "Source question"),
    ("batch_id", "Batch"),
    ("source_sha256", "Source SHA-256"),
)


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


def question_provenance(question):
    origin = question.get("origin")
    level = question.get("source_level") or question.get("level")
    parts = []
    if origin:
        parts.append(str(origin).title().replace("Epso", "EPSO"))
    if level:
        parts.append(str(level).upper())
    if not parts:
        return ui.TagList()

    details = [
        ui.tags.div(
            ui.tags.dt(label),
            ui.tags.dd(str(question[key])),
            class_="source-reference-row",
        )
        for key, label in SOURCE_REFERENCE_FIELDS
        if question.get(key) is not None
    ]
    children = [ui.p(" — ".join(parts), class_="question-origin")]
    if details:
        children.append(
            ui.tags.details(
                ui.tags.summary("Source reference"),
                ui.tags.dl(*details, class_="source-reference-list"),
                class_="source-reference",
            )
        )
    return ui.div(*children, class_="question-provenance")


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
.source-reference {
  color: var(--muted);
  font-size: .85rem;
  margin-top: .3rem;
}
.source-reference summary {
  cursor: pointer;
  width: fit-content;
}
.source-reference-list {
  margin: .35rem 0 .6rem;
}
.source-reference-row {
  display: grid;
  gap: .25rem .75rem;
  grid-template-columns: minmax(7rem, auto) minmax(0, 1fr);
  margin: .15rem 0;
}
.source-reference-row dt {
  font-weight: 600;
}
.source-reference-row dd {
  margin: 0;
  overflow-wrap: anywhere;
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
@media (max-width: 767px) {
  .page-shell { padding-top: 1.5rem; }
  .navbar { padding-left: .75rem; padding-right: .75rem; }
  .card-body { padding: 1rem; }
  .question-passage { padding: .85rem 1rem; }
  .source-reference-row { grid-template-columns: 1fr; gap: 0; }
  .question-table { min-width: 36rem; }
  .option-image { max-height: 11rem; }
}
"""

app_ui = ui.page_navbar(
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
                    ),
                    ui.input_select(
                        "study_section",
                        "Subject",
                        section_names,
                    ),
                    ui.input_action_button(
                        "study_start", "Start studying", class_="btn-primary"
                    ),
                    ui.p(
                        "Your progress is private to this session and resets when you leave.",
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
                    ui.input_action_button(
                        "sim_start", "Start simulation", class_="btn-primary"
                    ),
                    ui.p(
                        "Only configured sections are offered. Each simulation "
                        "uses original demonstration questions.",
                        class_="form-text",
                    ),
                    fill=False,
                ),
                ui.card(
                    ui.card_header("Simulation"),
                    ui.output_ui("sim_status"),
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
        "About",
        ui.div(
            ui.h1("Practice. Simulate. Improve."),
            ui.p("ExamPrep is an interactive portfolio demonstration with original sample questions, not an official exam preparation service."),
            ui.p("Study at your own pace or take a timed section. Your progress is temporary and isolated from other visitors."),
            class_="page-shell",
        ),
    ),
    title=ui.span("ExamPrep"),
    id="main_navigation",
    header=ui.tags.style(app_css),
    window_title="ExamPrep",
)


def server(input, _output, _session):
    workspace = tempfile.TemporaryDirectory(prefix="examprep-")
    store = Store(home=workspace.name)
    _session.on_ended(workspace.cleanup)
    revision = reactive.Value(0)
    feedback = reactive.Value("")
    session_id = reactive.Value(store.active())
    position = reactive.Value(0)

    def refresh():
        revision.set(revision.get() + 1)

    @reactive.calc
    def current_session():
        revision.get()
        sid = session_id.get()
        return store.session(sid) if sid else None

    @reactive.effect
    def expire_simulation():
        reactive.invalidate_later(1)
        sid = session_id.get()
        current = store.session(sid) if sid else None
        if not (
            current
            and current["mode"] == "mock"
            and current["status"] == "active"
        ):
            return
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
            feedback.set(str(exc))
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
            sid = store.start("mock", input.sim_section())
        except ValueError as exc:
            feedback.set(str(exc))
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
        answer_input_id = "sim_answer" if simulated else "study_answer"
        value = getattr(input, answer_input_id)()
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
    @reactive.event(input.sim_submit)
    def submit_simulation_answer():
        save_current_answer(simulated=True, require_response=True)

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
            position.set(min(position.get() + 1, len(current["items"]) - 1))
            feedback.set("")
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
        answer_input_id = (
            "sim_answer" if current["mode"] == "mock" else "study_answer"
        )
        if question["type"] == "mcq":
            choices = {
                option if isinstance(option, str) else option["id"]: render_option(option)
                for option in question["options"]
            }
            return ui.input_radio_buttons(
                answer_input_id,
                "Your answer",
                choices,
                selected=value,
            )
        if question["type"] == "text":
            return ui.input_text_area(
                answer_input_id, "Your answer", value=value, rows=6
            )
        return ui.input_text(answer_input_id, "Your answer", value=value)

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
        if not simulated:
            meta = f"Question {index + 1} of {len(questions)}"
            meta += (
                " · Foundations"
                if current["mode"] == "learn"
                else " · Exam-style practice"
            )
            children.append(ui.p(meta, class_="session-meta"))
        children.extend(
            [
                ui.p(
                    question["section"].title() + " · " + question["topic"],
                    class_="eyebrow",
                ),
                question_provenance(question),
                *question_context(
                    question, store.asset_url, store.read_passage
                ),
                ui.h3(question["stem"], class_="session-question"),
                answer_control(question, current),
            ]
        )
        if current["status"] == "active":
            children.extend(
                [
                    ui.div(
                        ui.input_action_button(
                            "sim_previous" if simulated else "study_previous",
                            "Previous",
                            class_="btn-outline-secondary",
                        ),
                        ui.input_action_button(
                            "sim_next" if simulated else "study_next",
                            "Next",
                            class_="btn-outline-secondary",
                        ),
                        ui.input_action_button(
                            "sim_submit" if simulated else "study_submit",
                            "Save answer",
                            class_="btn-primary",
                        ),
                        ui.input_action_button(
                            "sim_finish" if simulated else "study_finish",
                            "Submit simulation" if simulated else "Finish session",
                            class_="btn-outline-secondary",
                        ),
                        class_="d-flex flex-wrap gap-2 mt-3",
                    ),
                ]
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
                    question_provenance(question),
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
    def study_session():
        return session_card(current_session(), simulated=False)

    @render.ui
    def study_feedback():
        message = feedback.get()
        return ui.p(message, class_="feedback") if message else ui.TagList()

    @render.ui
    def sim_status():
        reactive.invalidate_later(1)
        current = current_session()
        if (
            not current
            or current["mode"] != "mock"
            or current["status"] != "active"
        ):
            return ui.TagList()
        remaining = store.remaining(current["id"])
        index = min(position.get(), len(current["items"]) - 1)
        countdown = (
            f" · {remaining // 60:02d}:{remaining % 60:02d} remaining"
            if remaining is not None
            else ""
        )
        return ui.p(
            f"Question {index + 1} of {len(current['items'])}{countdown}",
            class_="session-meta",
        )

    @render.ui
    def sim_session():
        return session_card(current_session(), simulated=True)

    @render.ui
    def sim_feedback():
        message = feedback.get()
        return ui.p(message, class_="feedback") if message else ui.TagList()

    @render.ui
    def dashboard_content():
        current = current_session()
        if (
            current
            and current["mode"] == "mock"
            and current["status"] == "active"
        ):
            return ui.div(
                "Dashboard results are hidden while a simulation is in progress.",
                class_="feedback",
            )

        metrics = store.metrics()
        rows = store.by_section()
        performance = (
            ui.tags.table(
                {"class": "table align-middle"},
                ui.tags.thead(
                    ui.tags.tr(
                        ui.tags.th("Section"),
                        ui.tags.th("Answers"),
                        ui.tags.th("Accuracy"),
                    )
                ),
                ui.tags.tbody(
                    *[
                        ui.tags.tr(
                            ui.tags.td(section_names.get(section, section)),
                            ui.tags.td(count),
                            ui.tags.td(
                                f"{accuracy:.0%}"
                                if accuracy is not None
                                else "—"
                            ),
                        )
                        for section, count, accuracy in rows
                    ]
                ),
            )
            if rows
            else ui.p("Saved answers will appear here as you study.", class_="muted")
        )
        return ui.TagList(
            ui.layout_columns(
                ui.card(
                    ui.div(str(metrics["attempts"]), class_="metric"),
                    ui.div("Saved answers", class_="metric-label"),
                    fill=False,
                ),
                ui.card(
                    ui.div(
                        f"{metrics['accuracy']:.0%}"
                        if metrics["accuracy"] is not None
                        else "—",
                        class_="metric",
                    ),
                    ui.div("Objective accuracy", class_="metric-label"),
                    fill=False,
                ),
                col_widths=(6, 6),
            ),
            ui.card(
                ui.card_header("Performance by section"),
                performance,
                fill=False,
            ),
            ui.p("Results reset when this session ends.", class_="muted"),
        )


app = App(
    app_ui,
    server,
    static_assets={},
)
