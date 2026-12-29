from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

GOAL_WORDS = {">=": "at least", "<=": "at most"}
TONES = {"PASS": "pass", "FAIL": "fail", "REPORT": "neutral"}
VERDICTS = {"PASS": "Goal met", "FAIL": "Goal not met", "REPORT": "No goal set"}
LATENCY_SCOPES = {"Thresholds": "All cases", "dev": "Development cases", "test": "Held-out cases"}
FACTS = {
    "date": r"^- Date: (\d{4}-\d{2}-\d{2})",
    "model": r"^- Model: (\S+)",
    "cases": r"^- Cases: (\d+) ",
    "held_out": r"^- Cases: \d+ \((\d+) held-out",
    "runs": r"^- Cases: .*, (\d+) runs each",
    "commit": r"^- Commit: ([0-9a-f]{7,40})\.",
    "overall": r"^- Overall: (PASS|FAIL)$",
    "model_p95": r"^- p95 model parse: ([\d.]+) s over",
    "passed_all": r"^- Cases that pass in all \d+ runs: (\d+) of",
}


def _fact(text: str, name: str) -> str:
    found = re.search(FACTS[name], text, re.M)
    if found is None:
        raise SystemExit(f"eval/RESULTS.md has no {name}")
    return found.group(1)


def _threshold_rows(section: str) -> list[list[str]]:
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in section.splitlines() if line.startswith("|")]
    return [row for row in rows if len(row) == 5 and row[4] in TONES]


def _sections(text: str) -> dict[str, list[list[str]]]:
    parts = re.split(r"^#{2,3} (.+)$", text, flags=re.M)
    tables = {title: _threshold_rows(body) for title, body in zip(parts[1::2], parts[2::2], strict=True)}
    return {title: rows for title, rows in tables.items() if rows}


def _goal(target: str) -> str:
    sign, _, bar = target.partition(" ")
    return f"{GOAL_WORDS[sign]} {bar}" if sign in GOAL_WORDS else "none"


def _metric(row: list[str]) -> dict[str, Any]:
    name, requirement, target, value, status = row
    number, _, rest = value.partition(" = ")
    counts = re.match(r"(\d+) of (\d+)", rest)
    return {
        "name": name,
        "value": f"{int(counts[1]):,} of {int(counts[2]):,}" if counts else number,
        "number": float(number),
        "hits": int(counts[1]) if counts else None,
        "total": int(counts[2]) if counts else None,
        "goal": _goal(target),
        "verdict": VERDICTS[status],
        "tone": TONES[status],
        "requirement": requirement,
    }


def results(root: Path) -> dict[str, Any]:
    text = (root / "eval/RESULTS.md").read_text(encoding="utf-8")
    run = {name: _fact(text, name) for name in ("date", "model", "commit")}
    counts = {name: int(_fact(text, name)) for name in ("cases", "held_out", "runs", "passed_all")}
    table = _sections(text)["Thresholds"]
    return {
        "run": {**run, **counts, "passed": _fact(text, "overall") == "PASS"},
        "results": [_metric(row) for row in table],
    }


def latency(root: Path) -> dict[str, Any]:
    text = (root / "eval/RESULTS.md").read_text(encoding="utf-8")
    steps, targets = [], set()
    for title, rows in _sections(text).items():
        scope = next((words for key, words in LATENCY_SCOPES.items() if key in title.split() or key == title), None)
        for row in rows:
            if scope and row[0] == "p95_latency_s":
                steps.append({"name": scope, "value": round(float(row[3]), 1)})
                targets.add(float(row[2].split()[1]))
    if len(steps) != len(LATENCY_SCOPES) or len(targets) != 1:
        raise SystemExit("eval/RESULTS.md does not have one latency row and one target for each scope")
    steps.append({"name": "Cases that call the model", "value": float(_fact(text, "model_p95"))})
    return {"unit": "s", "target": targets.pop(), "steps": steps}


def _expected(expected: dict[str, Any]) -> str:
    if "error_code" in expected:
        return f"The parse must fail with the error code {expected['error_code']}."
    words = "Each row must equal the row of the truth file."
    return f"{words} The fields of the report must be right too." if "report" in expected else words


def cases(root: Path) -> list[dict[str, Any]]:
    text = (root / "eval/RESULTS.md").read_text(encoding="utf-8")
    runs = int(_fact(text, "runs"))
    partial = {n: int(p) for n, p in re.findall(r"^- Case (\S+): (\d+) of \d+ runs pass", text, re.M)}
    listed = yaml.safe_load((root / "eval/cases.yaml").read_text(encoding="utf-8"))["cases"]
    unknown = partial.keys() - {case["id"] for case in listed}
    if unknown or len(listed) - len(partial) != int(_fact(text, "passed_all")):
        raise SystemExit("eval/RESULTS.md and eval/cases.yaml do not name the same cases")
    rows = []
    for case in listed:
        passed = partial.get(case["id"], runs)
        state = "pass" if passed == runs else "fail" if passed == 0 else "mixed"
        rows.append(
            {
                "id": case["id"],
                "format": case["input"]["format"],
                "reader": "model" if "model" in case["tags"] else "code",
                "split": case["split"],
                "passed": passed,
                "runs": runs,
                "state": state,
                "file": case["input"]["file"],
                "expected": _expected(case["expected"]),
            }
        )
    return sorted(rows, key=lambda row: row["id"])
