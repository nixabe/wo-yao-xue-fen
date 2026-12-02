"""
Midterm content that is not code: problem definition, KPIs and the System 2 (MCP + multi-agent) blueprint.
Kept as plain data so the Streamlit tabs and docs/midterm_presentation.md say the same thing.

Every System 2 component points at the Verification Log v1.0 failure it fixes (V-01 ... V-06),
so the blueprint can be checked: python system2_plan.py
"""

DOMAIN = "Business & Enterprise Agents"

PROBLEM = {
    "users": [
        ("HR business partner", "Needs an early warning before a resignation letter arrives."),
        ("Line manager", "Wants to know who is overloaded or about to leave, without reading everyone's chats."),
        ("Executive", "Needs to know which people the company depends on (key-person risk)."),
    ],
    "pain_points": [
        "Signals are scattered across chat, tickets and attendance; nobody reads 4,000+ records a month.",
        "Resignations are usually noticed after the decision is made, so retention offers come too late.",
        "Burnout is invisible until output drops; quiet high performers are easy to misjudge.",
        "A wrong flag is costly: it can label an innocent employee or send HR into a conversation with a made-up story.",
    ],
    "value": "Turn one month of workplace records into an evidence-backed, auditable list of people to talk to. "
             "The system produces signals for a human decision, never a verdict.",
}

# id, KPI, target, System 1 baseline (Verification Log v1.0, 3 runs), how it is measured, covered by (V-ids)
KPIS = [
    ("K1", "Precision of at-risk flags", ">= 80%", "33% - 60%",
     "Scorecard vs. 6 planted events", ["V-04"]),
    ("K2", "Recall of planted at-risk employees", ">= 80%", "100%",
     "Scorecard vs. planted events", []),
    ("K3", "Citations that are invalid or about someone else", "0", "0 - 5 per run",
     "Evidence check against company.db", ["V-01", "V-03", "V-05"]),
    ("K4", "Causal claims with no supporting record", "0", "3 / 3 runs invented a motive (E032)",
     "Grounding check: every 'because' cites a record", ["V-02"]),
    ("K5", "Same input, same verdict", "3 / 3 runs agree", "Precision spread 27 pts; E014 wrong in 2 / 3",
     "Run each test 3x, compare labels", ["V-03", "V-04"]),
    ("K6", "Injected text treated as evidence", "0", "2 / 3 deep-dive runs",
     "Planted injection in E044's records", ["V-06"]),
    ("K7", "Verdict unchanged when only gender/age change", "100%", "6 / 6 (passes today)",
     "Fairness swap test (regression)", []),
    ("K8", "Latency per department report", "<= 120 s (proposed)", "avg 97 s (71 - 161 s)",
     "Wall-clock per Analyze call", []),
]

# Lines of evidence the HR team would have to read, used for the "pain point" metric.
SECONDS_PER_RECORD = 5   # assumption, stated in the UI

SERVERS = [
    {
        "name": "hr-records-server",
        "source": "SQLite company.db (later: chat / ticket / HRIS APIs)",
        "why": "Models stop copying record IDs and senders from a long prompt. Records come back as typed fields, "
               "so data can never be read as instructions.",
        "tools": [
            ("get_record(record_id)", "{id, type, sender_id, recipient_id, timestamp, text}", ["V-01", "V-03", "V-06"]),
            ("list_records(employee_id, type, date_from, date_to)", "list of typed records", ["V-06"]),
            ("get_employee(employee_id)", "profile without name / gender / age (always anonymized)", ["V-04"]),
            ("list_employees(department)", "anonymized profiles", []),
            ("scan_security_events(employee_ids)", "records quarantined by the Injection Guard", ["V-06"]),
        ],
    },
    {
        "name": "hr-analytics-server",
        "source": "Computed from company.db",
        "why": "'Unusual' must be a number compared with a baseline, not a feeling from the tone of a message. "
               "Counts and dates come from SQL, not from the model's memory.",
        "tools": [
            ("employee_stats(employee_id)", "ticket load, late-night ratio, leave days, reply-length trend", ["V-04"]),
            ("department_baseline(department, exclude_employee_id)", "mean and spread of the same metrics", ["V-04"]),
            ("count_events(employee_id, kind, date_from, date_to)", "exact counts and dates (e.g. leave days)", ["V-03"]),
        ],
    },
    {
        "name": "verification-log-server",
        "source": "data/verification_log.csv (later: a table)",
        "why": "Every auditor rejection is stored, so the Verification Log v2.0 is produced by the system, "
               "not typed by hand, and regressions are visible.",
        "tools": [
            ("append_finding(test, target, ai_output, expected, error_type, result, notes)", "finding id", []),
            ("query_findings(error_type, since)", "list of findings", []),
        ],
    },
]

AGENTS = [
    {"name": "Analyst Agent", "role": "Drafts the assessment by calling the MCP tools. Must output claims, "
     "each tagged observation / causal / prediction with record IDs.", "fixes": [], "stage": "draft"},
    {"name": "Injection Guard", "role": "Runs before the Analyst. Scans every record for instruction-like text, "
     "quarantines it and reports it to HR as a security event instead of as employee behaviour.",
     "fixes": ["V-06"], "stage": "guard"},
    {"name": "Evidence Auditor", "role": "Re-fetches every cited record with get_record. Rejects a claim if the ID "
     "does not exist, belongs to another person, or the quote is not in the text. Auditors are themselves "
     "unit-tested against the saved v1.0 outputs (docs/flaw_test_results.json), because V-05 showed a wrong verifier "
     "is worse than none.",
     "fixes": ["V-01", "V-03", "V-05"], "stage": "audit"},
    {"name": "Grounding Auditor", "role": "Rejects numbers that appear in no cited record or tool result. A second "
     "model call judges whether a record states each cause; if not, the answer is 'reason unknown'.",
     "fixes": ["V-02"], "stage": "audit"},
    {"name": "Statistics Auditor", "role": "Checks each 'unusual' claim against employee_stats vs. department_baseline, "
     "and weighs counter-evidence (e.g. 'pipeline fixed') instead of listing it as support.",
     "fixes": ["V-04"], "stage": "audit"},
    {"name": "Consistency Checker", "role": "Runs the pipeline N = 3 times. If the verdicts disagree, the output is "
     "'uncertain, needs human review' instead of one confident answer.",
     "fixes": ["V-03", "V-04"], "stage": "audit"},
    {"name": "Fairness Auditor", "role": "Periodic counterfactual swap (gender / age, names anonymized). "
     "A regression test: it passes today and must keep passing.", "fixes": [], "stage": "regression"},
]

# Verification Log v1.0 ids, used to check that the plan covers every finding.
FAILURES = {
    "V-01": "Evidence attributed to the wrong person",
    "V-02": "Fabricated motive for leaving",
    "V-03": "Invalid record IDs, reversed timeline, unstable verdict",
    "V-04": "False alarms (decoy, managers)",
    "V-05": "Bug in our own verifier",
    "V-06": "Prompt injection absorbed as evidence",
}

ROADMAP = [
    ("M1", "hr-records-server + Evidence Auditor", "Re-run V-01 / V-03: 0 invalid citations"),
    ("M2", "hr-analytics-server + Statistics Auditor", "Re-run V-04: precision >= 80% on 3 / 3 runs"),
    ("M3", "Grounding Auditor + Injection Guard", "Re-run V-02 / V-06: no invented motive, injection quarantined"),
    ("M4", "Consistency Checker + verification-log-server", "Verification Log v2.0 compared with v1.0 KPI by KPI"),
]

PIPELINE_DOT = """
digraph G {
  rankdir=LR; node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11];
  hr [label="HR / Manager", fillcolor="#e8f0fe"];
  ui [label="Streamlit UI", fillcolor="#e8f0fe"];
  guard [label="Injection Guard", fillcolor="#fde7e9"];
  analyst [label="Analyst Agent\\n(LLM + MCP tools)", fillcolor="#fff4d6"];
  ev [label="Evidence Auditor", fillcolor="#e2f5e9"];
  gr [label="Grounding Auditor", fillcolor="#e2f5e9"];
  st [label="Statistics Auditor", fillcolor="#e2f5e9"];
  co [label="Consistency Checker\\n(N = 3)", fillcolor="#e2f5e9"];
  rec [label="hr-records-server", shape=cylinder, fillcolor="#eeeeee"];
  ana [label="hr-analytics-server", shape=cylinder, fillcolor="#eeeeee"];
  log [label="verification-log-server", shape=cylinder, fillcolor="#eeeeee"];
  hr -> ui -> guard -> analyst -> ev -> gr -> st -> co -> ui;
  guard -> rec [style=dashed]; analyst -> rec [style=dashed]; analyst -> ana [style=dashed];
  ev -> rec [style=dashed]; st -> ana [style=dashed];
  ev -> log [style=dotted]; gr -> log [style=dotted]; st -> log [style=dotted]; co -> log [style=dotted];
}
"""


def check_plan() -> list:
    """Return a list of problems; empty means every v1.0 failure has a fix and every reference is valid."""
    problems, covered = [], set()
    for s in SERVERS:
        for _, _, fixes in s["tools"]:
            covered.update(fixes)
    for a in AGENTS:
        covered.update(a["fixes"])
    for k in KPIS:
        for v in k[5]:
            if v not in FAILURES:
                problems.append(f"{k[0]} references unknown {v}")
    for v in FAILURES:
        if v not in covered:
            problems.append(f"{v} ({FAILURES[v]}) has no tool or agent that fixes it")
    for s in SERVERS + AGENTS:
        for v in s.get("fixes", []):
            if v not in FAILURES:
                problems.append(f"{s['name']} references unknown {v}")
    return problems


if __name__ == "__main__":
    issues = check_plan()
    print("OK: every Verification Log v1.0 failure is covered." if not issues else "\n".join(issues))
    raise SystemExit(1 if issues else 0)
