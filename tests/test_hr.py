"""
HR workspace logic: the saved analysis, who reaches the follow-up queue, next steps, follow-up records.

    python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hr_playbook as H  # noqa: E402


class SavedRun(unittest.TestCase):
    def test_the_saved_live_run_covers_every_department(self):
        run = H.load_saved_run()
        self.assertEqual(sorted(run), ["Customer Support", "Management", "Product", "R&D", "Sales"])
        self.assertTrue(all(r["source"] == H.SAVED_RUN_LABEL for r in run.values()))

    def test_queue_holds_risks_key_people_and_cases_for_a_human(self):
        items = [i for r in H.load_saved_run().values() for i in r["employees"] if H.needs_attention(i)]
        ids = {i["employee_id"] for i in items}
        self.assertTrue({"E012", "E032", "E044", "E008"} <= ids)                 # at risk, plus the key person
        self.assertTrue(any(i["status"] == "needs review" for i in items))      # vetoed labels stay visible
        first = min(items, key=H.priority)
        self.assertEqual(first["risk_level"], "high")


class NextSteps(unittest.TestCase):
    def test_every_risk_type_has_steps_and_a_warning(self):
        for t in H.SIGNALS:
            self.assertIn(t, H.PLAYBOOK)
            self.assertTrue(H.PLAYBOOK[t]["steps"] and H.PLAYBOOK[t]["avoid"])

    def test_steps_follow_only_confirmed_labels(self):
        self.assertEqual(H.next_steps({"risk_types": [], "status": "needs review"}), [])
        self.assertEqual([t for t, _ in H.next_steps({"risk_types": ["burnout"]})], [H.SIGNALS["burnout"]])

    def test_chinese_text_covers_the_same_content(self):
        self.assertEqual(set(H.SIGNALS_ZH), set(H.SIGNALS))
        self.assertEqual(set(H.STATUS_GUIDANCE_ZH), set(H.STATUS_GUIDANCE))
        self.assertEqual(set(H.FOLLOWUP_STATES_ZH), set(H.FOLLOWUP_STATES))
        for t, play in H.PLAYBOOK.items():
            self.assertEqual(len(H.PLAYBOOK_ZH[t]["steps"]), len(play["steps"]), t)
            self.assertTrue(H.PLAYBOOK_ZH[t]["who"] and H.PLAYBOOK_ZH[t]["avoid"])
        self.assertEqual([t for t, _ in H.next_steps({"risk_types": ["burnout"]}, zh=True)], [H.SIGNALS_ZH["burnout"]])

    def test_low_performance_is_never_a_disciplinary_step(self):
        self.assertIn("disciplinary", H.PLAYBOOK["low_performance"]["avoid"])


class FollowUps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TALENT_FOLLOWUP_PATH"] = str(Path(self.tmp.name) / "followups.json")

    def tearDown(self):
        os.environ.pop("TALENT_FOLLOWUP_PATH", None)
        self.tmp.cleanup()

    def test_saved_and_read_back_with_history(self):
        self.assertEqual(H.followup_status(H.load_followups(), "E032"), "Not started")
        H.save_followup("E032", "Conversation planned", "Sales manager", "2026-12-24", "Stay interview booked")
        H.save_followup("E032", "Resolved", "Sales manager", "", "Agreed on a new account")
        entry = H.load_followups()["E032"]
        self.assertEqual(entry["status"], "Resolved")
        self.assertEqual([h["status"] for h in entry["history"]], ["Conversation planned", "Resolved"])

    def test_unknown_status_is_refused(self):
        with self.assertRaises(ValueError):
            H.save_followup("E032", "Fired")


if __name__ == "__main__":
    unittest.main()
