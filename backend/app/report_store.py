import csv
import io
import json
import uuid
from datetime import datetime, timezone
from .config import REPORTS

REVIEWS = REPORTS / "reviews.jsonl"

def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

def save_run(results, metadata=None):
    data = {"id": uuid.uuid4().hex[:10], "created_at": datetime.now(timezone.utc).isoformat(), "results": results, **(metadata or {})}
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{data['id']}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data

def list_runs():
    runs = [_read_json(p) for p in REPORTS.glob("*.json") if p.name != "reviews.json"]
    return sorted((r for r in runs if r), key=lambda r: r.get("created_at", ""), reverse=True)

def get_run(run_id):
    if not run_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in run_id):
        return None
    return _read_json(REPORTS / f"{run_id}.json")

def save_review(data):
    REPORTS.mkdir(parents=True, exist_ok=True)
    review = {**data, "review_id": uuid.uuid4().hex[:10], "reviewed_at": datetime.now(timezone.utc).isoformat()}
    with REVIEWS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(review) + "\n")
    return review

def list_reviews():
    if not REVIEWS.exists():
        return []
    out = []
    for line in REVIEWS.read_text(encoding="utf-8").splitlines():
        try: out.append(json.loads(line))
        except json.JSONDecodeError: continue
    # Most recent decision wins for a finding.
    latest = {}
    for item in out: latest[item.get("finding_id")] = item
    return list(latest.values())

def findings_for(run):
    return [f for journey in (run or {}).get("results", []) for f in journey.get("findings", [])]

def findings_csv(run):
    buf = io.StringIO()
    fields = ["id", "title", "persona", "category", "severity", "step", "priority_score", "evidence", "impact", "recommendation", "source"]
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(findings_for(run))
    return buf.getvalue()

def jira_payload(run):
    issues = []
    for f in findings_for(run):
        issues.append({"fields": {"project": {"key": "UX"}, "summary": f.get("title", "UX finding"), "description": f"Persona: {f.get('persona')}\nCategory: {f.get('category')}\nSeverity: {f.get('severity')}\nEvidence: {f.get('evidence')}\nImpact: {f.get('impact')}\nSuggested fix: {f.get('recommendation')}", "issuetype": {"name": "Task"}, "labels": ["personaux", str(f.get("severity", "low")).lower()]}})
    return {"run_id": (run or {}).get("id"), "issues": issues}
