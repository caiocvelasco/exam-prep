import tempfile
import time
import unittest
from pathlib import Path
from engine import Store

class DemoTests(unittest.TestCase):
    def setUp(self):
        self.a = tempfile.TemporaryDirectory()
        self.b = tempfile.TemporaryDirectory()
        self.addCleanup(self.a.cleanup)
        self.addCleanup(self.b.cleanup)
        self.x = Store(self.a.name)
        self.y = Store(self.b.name)

    def test_bank_and_configuration(self):
        summary = self.x.question_bank_summary()
        self.assertEqual(summary["total"], 42)
        self.assertEqual(summary["by_origin"], {"official": 0, "unofficial": 0, "synthetic": 42})
        for section, cfg in self.x.config["sections"].items():
            self.assertEqual(cfg["minutes"], 5)
            self.assertEqual(cfg["count"], 1 if section == "written" else 3)
            sid = self.x.start("mock", section, "all")
            self.assertEqual(len(self.x.session(sid)["items"]), cfg["count"])
            self.x.finish(sid)

    def test_isolation_and_reset(self):
        sid = self.x.start("mock", "numerical")
        other = self.y.start("mock", "numerical")
        self.assertNotEqual(sid, other)
        q = self.x.session(sid)["items"][0]
        self.x.save(sid, q["id"], q["answer"])
        self.assertIsNone(self.y.session(sid))
        self.assertEqual(self.y.metrics()["attempts"], 0)
        with self.assertRaises(ValueError):
            self.x.reset_performance_history()
        self.x.finish(sid)
        self.x.reset_performance_history()
        self.assertEqual(self.x.metrics()["attempts"], 0)
        self.assertEqual(self.x.question_bank_summary()["total"], 42)
        self.assertEqual(self.y.active(), other)
        self.assertFalse((Path(self.a.name)/"backups").exists())

    def test_unanswered_and_dashboard(self):
        sid = self.x.start("mock", "numerical")
        q = self.x.session(sid)["items"][0]
        self.x.save(sid, q["id"], q["answer"])
        self.assertEqual(self.x.simulation_results(), [])
        self.x.finish(sid)
        self.assertEqual(self.x.mock_score(sid), (1, 3))
        self.assertEqual(self.x.simulation_results()[0]["score"], 1)
        self.assertEqual(self.x.by_section(), [])
        self.assertEqual(self.x.metrics()["completed_simulations"], 1)

    def test_selection_policies(self):
        sid = self.x.start("mock", "numerical", "unseen_only")
        for q in self.x.session(sid)["items"]:
            self.x.save(sid, q["id"], q["answer"])
        self.x.finish(sid)
        self.assertEqual(self.x.simulation_question_counts("numerical"), {"available": 5, "unseen": 2})
        with self.assertRaises(ValueError):
            self.x.start("mock", "numerical", "unseen_only")
        sid = self.x.start("mock", "numerical", "prioritize_unseen")
        self.assertEqual(len(self.x.session(sid)["items"]), 3)

    def test_synthetic_only(self):
        q = next(self.x.read_questions(Path("data/questions")))
        q["origin"] = "official"
        with self.assertRaises(ValueError):
            self.x.validate(q)

    def test_workspace_cleanup(self):
        with tempfile.TemporaryDirectory() as path:
            Store(path)
            self.assertTrue((Path(path)/"exam.duckdb").exists())
        self.assertFalse(Path(path).exists())

    def test_study_prioritization_and_coverage(self):
        sid = self.x.start("practice", "numerical")
        items = self.x.session(sid)["items"]
        incorrect = next(o for o in items[0]["options"] if o != items[0]["answer"])
        self.x.save(sid, items[0]["id"], incorrect)
        self.x.save(sid, items[1]["id"], items[1]["answer"])
        self.x.finish(sid)
        self.assertEqual(self.x.study_question_counts("practice", "numerical"),
                         {"available": 5, "unseen": 3})
        self.assertEqual({s:(t,u) for s,t,u in self.x.study_coverage()}["numerical"], (10,2))
        sid = self.x.start("practice", "numerical")
        ids = [q["id"] for q in self.x.session(sid)["items"]]
        self.assertEqual(ids[-2:], [items[0]["id"], items[1]["id"]])

if __name__ == "__main__":
    unittest.main()
