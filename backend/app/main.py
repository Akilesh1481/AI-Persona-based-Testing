
from pathlib import Path
import asyncio
import sys
import json
import socket
import ipaddress
import re

from collections import defaultdict, deque
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response

from .config import SCREENSHOTS, DEMO_URL
from .personas import PERSONAS
from .browser_runner import run_all
from .analyzer import analyze
from .report_store import (
    save_run,
    save_review,
    list_runs,
    get_run,
    list_reviews,
    findings_csv,
    jira_payload
)
from .models import ReviewRequest, RunRequest


if sys.platform == "win32":
    asyncio.set_event_loop_policy(
        asyncio.WindowsProactorEventLoopPolicy()
    )


ROOT = Path(__file__).resolve().parents[2]

app = FastAPI(
    title="PersonaUX AI",
    version="2.0.0",
    description="Persona-based browser UX and accessibility testing"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_methods=["*"],
    allow_headers=["*"]
)

app.mount(
    "/screenshots",
    StaticFiles(directory=SCREENSHOTS),
    name="screenshots"
)


@app.get("/")
async def root():
    return {
        "name": "PersonaUX AI",
        "status": "running",
        "version": "2.0.0"
    }


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/personas")
async def personas():
    return PERSONAS


@app.get("/demo")
async def demo():
    return FileResponse(ROOT / "demo" / "index.html")


def validate_target_url(raw_url):
    value = (raw_url or DEMO_URL).strip()

    try:
        parsed = urlparse(value)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError(
                "Enter a valid http:// or https:// website URL."
            )

        if parsed.username or parsed.password:
            raise ValueError(
                "URLs containing usernames or passwords are not allowed."
            )

        if parsed.port and not (1 <= parsed.port <= 65535):
            raise ValueError("Invalid website port.")

        host = parsed.hostname.lower().rstrip(".")
        demo_host = (urlparse(DEMO_URL).hostname or "").lower()

        if host in ("localhost", "127.0.0.1", "::1"):
            if (
                value.rstrip("/") != DEMO_URL.rstrip("/")
                or host != demo_host
            ):
                raise ValueError(
                    "Local/private network targets are blocked."
                )

            return value

        addresses = {
            ipaddress.ip_address(x[4][0])
            for x in socket.getaddrinfo(
                host,
                parsed.port or (
                    443 if parsed.scheme == "https" else 80
                ),
                type=socket.SOCK_STREAM
            )
        }

        if not addresses or any(
            not ip.is_global for ip in addresses
        ):
            raise ValueError(
                "Private, local, and non-public network targets are blocked."
            )

        return value

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc) or "Invalid target URL."
        )


@app.post("/api/run-test")
async def run_test(req: RunRequest | None = None):
    try:
        target_url = validate_target_url(
            req.target_url if req else None
        )

        journeys = await run_all(PERSONAS, target_url)

        for journey in journeys:
            journey["findings"] = analyze(
                journey["persona"],
                journey
            )

        report = save_run(
            journeys,
            metadata={
                "target_url": target_url,
                "execution_mode": (
                    "demo"
                    if target_url.rstrip("/") == DEMO_URL.rstrip("/")
                    else "read_only_generic"
                )
            }
        )

        completed = sum(
            bool(j["completed"]) for j in journeys
        )

        if journeys and completed == len(journeys):
            status = "completed"
        elif completed > 0:
            status = "partial"
        else:
            status = "failed"

        findings = [
            f
            for j in journeys
            for f in j.get("findings", [])
        ]

        return {
            "status": status,
            "run_id": report["id"],
            "results": journeys,
            "summary": {
                "personas": len(journeys),
                "completed": completed,
                "failed": sum(
                    j["status"] == "failed"
                    for j in journeys
                ),
                "incomplete": sum(
                    j["status"] == "incomplete"
                    for j in journeys
                ),
                "abandoned": len(journeys) - completed,
                "findings": len(findings),
                "high_priority": sum(
                    f.get("severity") in ("High", "Critical")
                    for f in findings
                )
            }
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Test execution failed: {str(exc)}"
        )


@app.post("/api/review")
async def review(req: ReviewRequest):
    known = {
        f.get("id")
        for r in list_runs()
        for f in [
            x
            for j in r.get("results", [])
            for x in j.get("findings", [])
        ]
    }

    if req.finding_id not in known:
        raise HTTPException(
            status_code=404,
            detail="Finding not found in saved runs"
        )

    return {
        "status": "saved",
        "review": save_review(req.model_dump())
    }


@app.get("/api/reviews")
async def reviews():
    return list_reviews()


@app.get("/api/runs")
async def runs():
    return [
        {
            "id": r["id"],
            "created_at": r.get("created_at"),
            "personas": len(r.get("results", [])),
            "findings": sum(
                len(j.get("findings", []))
                for j in r.get("results", [])
            ),
            "completed": sum(
                bool(j.get("completed"))
                for j in r.get("results", [])
            ),
            "target_url": r.get("target_url", DEMO_URL)
        }
        for r in list_runs()
    ]


@app.get("/api/runs/{run_id}")
async def run_detail(run_id: str):
    run = get_run(run_id)

    if not run:
        raise HTTPException(
            status_code=404,
            detail="Run not found"
        )

    return run


@app.get("/api/leaderboard")
async def leaderboard():
    totals = {}

    for r in list_runs():
        for j in r.get("results", []):
            name = j.get("persona", {}).get("name", "Unknown")

            item = totals.setdefault(
                name,
                {
                    "persona": name,
                    "runs": 0,
                    "completed": 0,
                    "findings": 0,
                    "high_priority": 0,
                    "avg_duration": 0.0
                }
            )

            item["runs"] += 1
            item["completed"] += int(bool(j.get("completed")))
            item["findings"] += len(j.get("findings", []))

            item["high_priority"] += sum(
                f.get("severity") in ("High", "Critical")
                for f in j.get("findings", [])
            )

            item["avg_duration"] += float(
                j.get("duration_seconds", 0)
            )

    for x in totals.values():
        x["avg_duration"] = round(
            x["avg_duration"] / max(x["runs"], 1),
            2
        )

        x["completion_rate"] = round(
            100 * x["completed"] / max(x["runs"], 1),
            1
        )

    return sorted(
        totals.values(),
        key=lambda x: (-x["findings"], x["persona"])
    )


@app.get("/api/heatmap")
async def heatmap():
    cells = {}

    for r in list_runs():
        for j in r.get("results", []):
            steps = j.get("steps", [])

            for s in steps:
                key = str(s.get("step", 0))

                c = cells.setdefault(
                    key,
                    {
                        "step": int(key),
                        "label": s.get("target", "Step"),
                        "visits": 0,
                        "issues": 0,
                        "abandonments": 0
                    }
                )

                c["visits"] += 1

                c["issues"] += sum(
                    1
                    for f in j.get("findings", [])
                    if str(f.get("step")) == key
                )

                c["abandonments"] += int(
                    not j.get("completed")
                    and bool(steps)
                    and s is steps[-1]
                )

    return sorted(
        cells.values(),
        key=lambda x: x["step"]
    )


@app.get("/api/export/findings.csv")
async def export_csv(run_id: str | None = None):
    run = (
        get_run(run_id)
        if run_id
        else (list_runs()[0] if list_runs() else None)
    )

    if not run:
        raise HTTPException(
            status_code=404,
            detail="No saved run available"
        )

    return Response(
        findings_csv(run),
        media_type="text/csv",
        headers={
            "Content-Disposition":
            f"attachment; filename=personaux-{run['id']}-findings.csv"
        }
    )


@app.get("/api/export/jira.json")
async def export_jira(run_id: str | None = None):
    run = (
        get_run(run_id)
        if run_id
        else (list_runs()[0] if list_runs() else None)
    )

    if not run:
        raise HTTPException(
            status_code=404,
            detail="No saved run available"
        )

    return jira_payload(run)


# =====================================================
# BEFORE / AFTER COMPARISON
# =====================================================

@app.get("/api/compare")
async def compare(before: str, after: str):

    a = get_run(before)
    b = get_run(after)

    if not a or not b:
        raise HTTPException(
            status_code=404,
            detail="Both run IDs must exist"
        )

    if before == after:
        raise HTTPException(
            status_code=400,
            detail="Please select two different runs"
        )

    def normalize(value):
        return re.sub(
            r"\s+",
            " ",
            str(value or "").strip().lower()
        )

    def collect_findings(run):
        findings = []

        for journey in run.get("results", []):
            persona_data = journey.get("persona", {})

            if isinstance(persona_data, dict):
                persona = persona_data.get("name", "Unknown")
            else:
                persona = str(persona_data or "Unknown")

            for finding in journey.get("findings", []):
                item = dict(finding)
                item["persona"] = item.get("persona") or persona
                findings.append(item)

        return findings

    def fingerprint(finding):
        return (
            normalize(finding.get("persona")),
            normalize(finding.get("category")),
            normalize(finding.get("title"))
        )

    before_findings = collect_findings(a)
    after_findings = collect_findings(b)

    before_groups = defaultdict(deque)
    after_groups = defaultdict(deque)

    for finding in before_findings:
        before_groups[fingerprint(finding)].append(finding)

    for finding in after_findings:
        after_groups[fingerprint(finding)].append(finding)

    resolved = []
    new_issues = []
    still_present = []
    severity_changes = []

    for key in set(before_groups) | set(after_groups):

        old_items = before_groups[key]
        new_items = after_groups[key]

        common = min(
            len(old_items),
            len(new_items)
        )

        for _ in range(common):

            old = old_items.popleft()
            new = new_items.popleft()

            old_severity = old.get("severity", "Unknown")
            new_severity = new.get("severity", "Unknown")

            comparison = {
                "title": new.get("title", "Untitled finding"),
                "persona": new.get("persona", "Unknown"),
                "category": new.get("category", "Other"),
                "before_severity": old_severity,
                "after_severity": new_severity,
                "before": old,
                "after": new
            }

            if normalize(old_severity) != normalize(new_severity):
                severity_changes.append(comparison)
            else:
                still_present.append(comparison)

        resolved.extend(list(old_items))
        new_issues.extend(list(new_items))

    def metrics(run, findings):
        journeys = run.get("results", [])

        completed = sum(
            bool(j.get("completed"))
            for j in journeys
        )

        return {
            "run_id": run["id"],
            "created_at": run.get("created_at"),
            "target_url": run.get("target_url", DEMO_URL),
            "personas": len(journeys),
            "completed": completed,
            "completion_rate": round(
                100 * completed / max(len(journeys), 1),
                1
            ),
            "findings": len(findings),
            "high_priority": sum(
                f.get("severity") in ("High", "Critical")
                for f in findings
            ),
            "accessibility_findings": sum(
                normalize(f.get("category")) == "accessibility"
                for f in findings
            )
        }

    before_metrics = metrics(a, before_findings)
    after_metrics = metrics(b, after_findings)

    persona_names = sorted(
        {
            f.get("persona", "Unknown")
            for f in before_findings + after_findings
        }
    )

    persona_comparison = []

    for persona in persona_names:

        old_count = sum(
            f.get("persona", "Unknown") == persona
            for f in before_findings
        )

        new_count = sum(
            f.get("persona", "Unknown") == persona
            for f in after_findings
        )

        persona_comparison.append({
            "persona": persona,
            "before_findings": old_count,
            "after_findings": new_count,
            "resolved": sum(
                f.get("persona") == persona
                for f in resolved
            ),
            "new": sum(
                f.get("persona") == persona
                for f in new_issues
            ),
            "still_present": sum(
                f.get("persona") == persona
                for f in still_present
            ),
            "severity_changed": sum(
                f.get("persona") == persona
                for f in severity_changes
            )
        })

    return {
        "before": before_metrics,
        "after": after_metrics,

        "delta": {
            key: round(
                after_metrics[key] - before_metrics[key],
                1
            )
            for key in (
                "completion_rate",
                "findings",
                "high_priority",
                "accessibility_findings"
            )
        },

        "summary": {
            "resolved": len(resolved),
            "new": len(new_issues),
            "still_present": len(still_present),
            "severity_changed": len(severity_changes)
        },

        "resolved": resolved,
        "new": new_issues,
        "still_present": still_present,
        "severity_changes": severity_changes,

        "persona_comparison": persona_comparison
    }
