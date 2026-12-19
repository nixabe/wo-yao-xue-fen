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


import hr_governance as G  # noqa: E402
from datetime import date  # noqa: E402


class WorkspaceView(unittest.TestCase):
    def test_performance_signals_never_reach_the_workspace(self):
        items = [H.hr_view(i) for r in H.load_saved_run().values() for i in r["employees"]]
        self.assertFalse(any("low_performance" in i["risk_types"] for i in items))
        self.assertFalse(any(v["risk_type"] == "low_performance" for i in items for v in i["vetoed"]))
        e021 = next(i for i in items if i["employee_id"] == "E021")     # only a vetoed performance label
        self.assertFalse(H.needs_attention(e021))
        self.assertEqual(H.next_steps({"risk_types": ["low_performance"]}), [])

    def test_other_signals_are_untouched(self):
        e032 = next(H.hr_view(i) for r in H.load_saved_run().values() for i in r["employees"]
                    if i["employee_id"] == "E032")
        self.assertEqual((e032["risk_level"], e032["risk_types"]), ("high", ["attrition"]))

    def test_claim_sources_tell_chat_from_numbers(self):
        claim = {"evidence": [{"record_id": "M01842"}, {"record_id": "STATS"}, {"record_id": "A00012"}]}
        self.assertEqual(H.claim_sources(claim), ["message", "statistics", "attendance"])
        self.assertEqual(H.read_from_messages({"claims": [claim, {"evidence": [{"record_id": "STATS"}]}]}), 1)


class Governance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TALENT_GOVERNANCE_PATH"] = str(Path(self.tmp.name) / "governance.json")

    def tearDown(self):
        os.environ.pop("TALENT_GOVERNANCE_PATH", None)
        self.tmp.cleanup()

    def test_roles_limit_what_is_seen(self):
        depts = ["R&D", "Sales"]
        self.assertEqual(G.visible_departments("manager", "Sales", depts), ["Sales"])
        self.assertEqual(G.visible_departments("hr", "Sales", depts), depts)
        self.assertFalse(G.sees_people("executive"))
        self.assertFalse(G.handles_requests("manager"))

    def test_only_supportive_purposes_exist_and_every_look_is_logged(self):
        self.assertNotIn("performance", " ".join(G.PURPOSE_NAMES.values()).lower())
        with self.assertRaises(ValueError):
            G.log_access("hr", "Sales", "performance_review", ["E032"])
        G.log_access("manager", "Sales", "support", ["E032"])
        views = G.access_log_for("E032")
        self.assertEqual((views[0]["role"], views[0]["purpose"]), ("manager", "support"))

    def test_opt_out_takes_effect_and_can_be_withdrawn(self):
        req = G.add_request("E032", "opt_out", "Please leave me out")
        self.assertEqual(req["status"], "done")
        self.assertIn("E032", G.opted_out())
        G.withdraw_opt_out("E032")
        self.assertNotIn("E032", G.opted_out())

    def test_requests_are_kept_until_closed(self):
        req = G.add_request("E012", "contest", "The overtime was a planned release")
        self.assertEqual(G.load()["requests"][0]["status"], "open")
        G.close_request(req["id"], "Talked it through")
        self.assertEqual(G.load()["requests"][0]["status"], "done")

    def test_retention_deletes_old_records(self):
        self.assertTrue(G.expired("2026-12-11", today=date(2027, 3, 11)))
        self.assertFalse(G.expired("2026-12-11", today=date(2027, 3, 10)))
        follow = {"E1": {"updated": "2026-01-01 10:00"}, "E2": {"updated": "2026-12-01 10:00"}}
        kept, _, counts = G.purge(follow, today=date(2026, 12, 17))
        self.assertEqual((list(kept), counts["followups"]), (["E2"], 1))

    def test_employee_report_holds_results_follow_up_and_views(self):
        G.log_access("hr", "Sales", "support", ["E032"])
        report = G.employee_report("E032", H.load_saved_run(), {"E032": {"status": "In progress"}})
        self.assertTrue(report["analysis"] and report["views"])
        self.assertEqual(report["follow_up"]["status"], "In progress")
        self.assertIn("M02679", report["analysis"][0]["records_cited"])


class PurposeScope(unittest.TestCase):
    def setUp(self):
        self.items = {i["employee_id"]: H.hr_view(i) for r in H.load_saved_run().values() for i in r["employees"]}

    def shown(self, purpose):
        return sorted(e for e, i in self.items.items() if H.needs_attention(i) and G.fits_purpose(i, purpose))

    def test_each_purpose_shows_only_the_people_it_needs(self):
        self.assertEqual(self.shown("support"), ["E012", "E032", "E044"])
        self.assertEqual(self.shown("workload"), ["E012"])
        self.assertEqual(self.shown("continuity"), ["E008"])
        self.assertEqual(self.shown("review"), ["E041"])

    def test_everyone_in_the_queue_fits_some_purpose(self):
        queue = [i for i in self.items.values() if H.needs_attention(i)]
        self.assertTrue(all(any(G.fits_purpose(i, p) for p in G.PURPOSES) for i in queue))
        self.assertEqual(G.purpose_for(self.items["E008"]), "continuity")


class StoredAnalyses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TALENT_ANALYSES_PATH"] = str(Path(self.tmp.name) / "analyses.json")
        os.environ["TALENT_GOVERNANCE_PATH"] = str(Path(self.tmp.name) / "governance.json")

    def tearDown(self):
        os.environ.pop("TALENT_ANALYSES_PATH", None)
        os.environ.pop("TALENT_GOVERNANCE_PATH", None)
        self.tmp.cleanup()

    def test_a_new_analysis_replaces_the_demo_data_and_survives_a_reload(self):
        before = H.latest_results()
        self.assertEqual(before["Sales"]["source"], H.SAVED_RUN_LABEL)
        result = {"employees": [], "security_events": [], "runs": 3, "direct_messages": False,
                  "prompt": "record text", "raw": ["..."], "trace": [{"tool": "x"}]}
        H.save_analysis("Sales", result, "hr")
        after = H.latest_results()                          # read back from the file, as after a reload
        self.assertEqual((after["Sales"]["employees"], after["Sales"]["run_by"]), ([], "hr"))
        self.assertFalse(after["Sales"]["direct_messages"])
        self.assertNotIn("prompt", after["Sales"])          # record text and traces are not kept
        self.assertEqual(after["R&D"]["source"], H.SAVED_RUN_LABEL)    # other departments keep the demo data

    def test_running_an_analysis_is_logged_without_a_purpose(self):
        G.log_access("hr", "Sales", "", ["E032"], action="analysis")
        self.assertEqual(G.access_log_for("E032")[0]["action"], "analysis")
        with self.assertRaises(ValueError):
            G.log_access("hr", "Sales", "", ["E032"])         # looking at results always needs a purpose


class Disagreements(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TALENT_FEEDBACK_PATH"] = str(Path(self.tmp.name) / "feedback.json")
        os.environ["TALENT_GOVERNANCE_PATH"] = str(Path(self.tmp.name) / "governance.json")

    def tearDown(self):
        os.environ.pop("TALENT_FEEDBACK_PATH", None)
        os.environ.pop("TALENT_GOVERNANCE_PATH", None)
        self.tmp.cleanup()

    def test_kept_with_what_it_was_about_and_can_be_withdrawn(self):
        item = {"risk_types": ["attrition", "low_performance"], "risk_level": "medium", "status": "confirmed"}
        H.save_disagreement("E032", "Sales", item, "Context the records do not show", "Family move", "hr")
        current = H.active_disagreement(H.load_feedback(), "E032")
        self.assertEqual((current["signals"], current["level"]), (["attrition"], "medium"))   # hidden signal left out
        H.withdraw_disagreement("E032")
        self.assertIsNone(H.active_disagreement(H.load_feedback(), "E032"))
        self.assertEqual(len(H.disagreement_rows(H.load_feedback())), 1)                   # still a test case
        with self.assertRaises(ValueError):
            H.save_disagreement("E032", "Sales", item, "Because I say so", "", "hr")

    def test_track_record_per_signal(self):
        items = {"E032": {"risk_types": ["attrition"]}, "E012": {"risk_types": ["burnout"]},
                 "E044": {"risk_types": ["attrition"]}}
        H.save_disagreement("E032", "Sales", items["E032"], "Normal for this role or this period", "", "hr")
        follow = {"E012": {"outcome": "Workload or role adjusted"}, "E044": {"outcome": ""}}     # E044 still open
        record = H.track_record(items, follow, H.load_feedback())
        self.assertEqual(record["signals"], {"attrition": {"useful": 0, "wrong": 1},
                                             "burnout": {"useful": 1, "wrong": 0}})
        self.assertEqual((record["disagreed"], record["flagged"]), (1, 3))

    def test_old_disagreements_expire_and_employees_can_see_them(self):
        H.write_feedback({"E001": [{"time": "2025-01-01 10:00", "reason": "Other"}]})
        self.assertEqual(H.load_feedback(), {})
        H.save_disagreement("E032", "Sales", {"risk_types": ["attrition"]}, "Other", "", "hr")
        report = G.employee_report("E032", H.load_saved_run(), {}, feedback=H.load_feedback())
        self.assertEqual(report["hr_disagreements"][0]["reason"], "Other")
        G.log_access("hr", "Sales", "support", ["E032"], action="disagreement")


class WeeklyDigest(unittest.TestCase):
    def test_counts_and_ids_only(self):
        import analysis
        results = H.load_saved_run()
        follow = {"E012": {"status": "In progress", "next_date": "2026-12-01"}}
        digest = H.weekly_digest(results, follow, "2026-12-19", zh=True)
        self.assertIn("E012 (R&D)", digest)
        self.assertIn("逾期 1 件", digest)
        names = analysis.load_tables()["employees"].name.tolist()
        claims = [c["text"] for r in results.values() for i in r["employees"] for c in i.get("claims", [])]
        self.assertFalse(any(n in digest for n in names))                 # safe to forward: no names ...
        self.assertFalse(any(c in digest for c in claims))                # ... and nothing written about anyone
        executive = H.weekly_digest(results, follow, "2026-12-19", people=False)
        self.assertNotIn("E012", executive)
