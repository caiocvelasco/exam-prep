"""Read-only Learning Centre integration for the public ExamPrep simulator."""
from pathlib import Path
from shiny import ui

SITE = Path(__file__).resolve().parent / "learning" / "_site"
PAGES = ("index.html", "orientation.html", "reasoning.html",
         "field/index.html", "field/guides.html", "written.html", "methodology.html")

def site_ready(site=SITE):
    return all((site / p).is_file() for p in PAGES)

def application_assets(existing, site=SITE):
    result = dict(existing)
    if site_ready(site):
        result["/learning"] = site.resolve()
    return result

def learning_panel(site=SITE):
    if not site_ready(site):
        return ui.nav_panel("Learn", ui.div(
            ui.h1("Learning Centre"),
            ui.p("Learning resources are temporarily unavailable. Study and Simulate remain functional."),
            class_="page-shell"))
    return ui.nav_panel("Learn", ui.div(ui.tags.iframe(
        src=f"./learning/index.html?v={max((site / p).stat().st_mtime_ns for p in PAGES)}",
        title="ExamPrep Learning Centre", loading="lazy",
        style="display:block;width:100%;height:calc(100dvh - 76px);min-height:420px;border:0;"),
        style="width:100%;"))
