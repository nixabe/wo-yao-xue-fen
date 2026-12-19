"""
Clef-Flash as the judge of the Grounding Auditor.

Clef-Flash is a self-hosted decision model: it writes no text. It reads a `state` and answers questions with
probabilities (POST {CLEF_BASE_URL}/systemone). That is what a judge needs, and nothing is sampled, so the same
sentence with the same records always gets the same verdict.

    judge = ClefJudge()                                  # CLEF_BASE_URL, CLEF_API_KEY, CLEF_MODEL
    verdicts = judge.verdicts(items, facts, context)     # same shape as agents.judge_verdicts

It cannot be the Analyst, which has to write sentences: that still needs a generative model.
"""
import json
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from system2 import agents as A

SUPPORT_MIN = 0.5      # P(supported) at or above this keeps the sentence
CAUSE_MIN = 0.5        # P(the record states the cause in words) at or above this, and the code check, give a "why"
PARALLEL = 8

# How the question is put decides how well this model answers. Measured on hand-labelled sentences (2026-12-11):
# a short question at the end of the state with the options "true" / "false" separates them cleanly (true >= 0.92,
# false <= 0.02 on record claims); long descriptions of the options did not (true 0.25-0.72).
TRUE_FALSE = {"true": "true", "false": "false"}


def support_state(eid: str, claim: dict, facts: dict, context: dict) -> str:
    blocks = A.judge_blocks([(eid, claim)], facts, context, numbered=False)
    data, records = blocks[:-1], blocks[-1].split("\n", 1)[1]           # the last block is "CLAIM ...\nRECORDS:..."
    return ("\n\n".join(data) + f"\n\n{records}\n\nQuestion: do the data above show every factual detail of the "
            f"following sentence about {eid}? \"{claim['text']}\"")


def cause_state(eid: str, claim: dict, ev: dict) -> str:
    return (f"RECORD:\n{A._record_line(ev)}\n\nQuestion: does the writer of this record say in words why, giving a "
            f"cause, reason or motive, for the following about {eid}? \"{claim['text']}\"")


class ClefError(RuntimeError):
    pass


class ClefJudge:
    name = "Clef-Flash"

    def __init__(self, base_url: str = "", api_key: str = "", model: str = "", timeout: float = 60):
        url = (base_url or os.environ.get("CLEF_BASE_URL", "")).strip().rstrip("/")
        if not url:
            raise ValueError("No server address for Clef-Flash. Enter it or set CLEF_BASE_URL.")
        self.url = (url if url.endswith("/v1") else url + "/v1") + "/systemone"
        self.api_key = api_key or os.environ.get("CLEF_API_KEY", "")
        self.model = model or os.environ.get("CLEF_MODEL", "clef-flash")
        self.timeout = timeout
        self.requests = 0               # decision requests: no tokens are generated, so they are counted instead

    def ask(self, state: str, questions: dict) -> dict:
        """questions: {name: {option: description}}. Returns {name: {option: probability}}."""
        body = {"model": self.model, "state": state,
                "questions": {k: {"type": "choice", "criteria": v} for k, v in questions.items()}}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(self.url, json.dumps(body).encode("utf-8"), headers)
        self.requests += 1              # one increment per request; a lost update under threads only undercounts
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            raise ClefError(f"Clef-Flash answered {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ClefError(f"Clef-Flash is not reachable at {self.url}: {exc}") from exc
        return {k: v["probabilities"] for k, v in data["answers"].items()}

    def _verdict(self, eid: str, claim: dict, facts: dict, context: dict) -> dict:
        try:
            p = self.ask(support_state(eid, claim, facts, context), {"q": TRUE_FALSE})["q"]["true"]
            verdict = {"supported": p >= SUPPORT_MIN, "stated": False, "probability": round(p, 4),
                       "problem": "" if p >= SUPPORT_MIN else f"{self.name}: probability {p:.2f} that the data show it"}
            if verdict["supported"] and A.is_causal(claim):
                # Same rule as for a generative judge: the "why" must be words in a cited record that explain something.
                for ev in claim["evidence"]:
                    if "metric" in ev or not A.CAUSE_MARKER.search(ev["text"]):
                        continue
                    if self.ask(cause_state(eid, claim, ev), {"q": TRUE_FALSE})["q"]["true"] >= CAUSE_MIN:
                        verdict["stated"] = True
                        break
            return verdict
        except (ClefError, KeyError, TypeError, ValueError) as exc:     # shown as "unchecked", never as supported
            return {"supported": None, "stated": False, "problem": str(exc)[:200]}

    def verdicts(self, items: list, facts: dict, context: dict) -> list:
        """items: [(employee_id, claim)]. One request per claim, a few at a time."""
        with ThreadPoolExecutor(PARALLEL) as pool:
            return list(pool.map(lambda item: self._verdict(*item, facts, context), items))
