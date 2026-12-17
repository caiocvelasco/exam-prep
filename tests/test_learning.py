import tempfile
import unittest
from pathlib import Path
from shiny import ui
from learning_integration import SITE, PAGES, site_ready, learning_panel, application_assets

class LearningTests(unittest.TestCase):
    def test_prebuilt_public_pages(self):
        self.assertTrue(site_ready())
        self.assertEqual(len(PAGES), 7)
        for page in PAGES:
            html = (SITE / page).read_text(encoding="utf-8")
            qmd = (SITE.parent / page.replace(".html", ".qmd")).read_text(encoding="utf-8")
            self.assertIn("ExamPrep", html)
            for text in (html, qmd):
                self.assertNotIn("EPSO/", text)
                self.assertNotIn("data/private/", text)
                self.assertNotIn("epso.duckdb", text)
    def test_mount_and_missing_build(self):
        self.assertEqual(application_assets({})["/learning"], SITE.resolve())
        page = str(ui.page_navbar(learning_panel(), title="ExamPrep"))
        self.assertIn("learning/index.html", page)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(site_ready(Path(tmp)))
            self.assertEqual(application_assets({}, Path(tmp)), {})
            html = str(ui.page_navbar(learning_panel(Path(tmp)), title="ExamPrep"))
            self.assertIn("temporarily unavailable", html)

if __name__ == "__main__":
    unittest.main()
