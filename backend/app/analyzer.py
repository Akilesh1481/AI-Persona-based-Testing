
import uuid


def fallback(persona, journey):
    findings = []

    for item in journey.get("accessibility", []):
        findings.append({
            "id": uuid.uuid4().hex[:8],
            "title": item.get("title", "Accessibility issue"),
            "persona": persona["name"],
            "category": item.get("category", "Accessibility"),
            "severity": item.get("severity", "Medium"),
            "step": item.get("step", 1),
            "steps": item.get("steps", [item.get("step", 1)]),
            "pages": item.get("pages", []),
            "affected_count": item.get("affected_count", 1),
            "examples": item.get("examples", []),
            "evidence": item.get("evidence", "Accessibility issue detected"),
            "impact": "The observed condition may affect usability.",
            "recommendation": item.get(
                "recommendation",
                "Review and fix the identified accessibility issue."
            ),
            "priority_score": {
                "Critical": 12,
                "High": 9,
                "Medium": 6,
                "Low": 3
            }.get(item.get("severity", "Medium"), 3),
            "source": "Automated accessibility check"
        })

    if not journey.get("completed") and journey.get("errors"):
        findings.append({
            "id": uuid.uuid4().hex[:8],
            "title": "Automated journey did not complete",
            "persona": persona["name"],
            "category": "Test Execution",
            "severity": "High",
            "step": len(journey.get("steps", [])),
            "evidence": "; ".join(
                str(error) for error in journey["errors"]
            ),
            "impact": "The intended task could not be verified.",
            "recommendation": "Resolve the execution error and rerun the test.",
            "priority_score": 9,
            "source": "Browser execution"
        })

    return findings


def analyze(persona, journey):
    """
    Analyze a persona journey and return UX findings.
    Currently uses the deterministic fallback analyzer.
    """
    return fallback(persona, journey)
