
import json
import logging
import os
import time
import uuid

from google import genai
from google.genai import errors

from .config import GEMINI_API_KEY, GEMINI_MODEL


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

logger = logging.getLogger(__name__)

SEVERITY_SCORES = {
    "Critical": 12,
    "High": 9,
    "Medium": 6,
    "Low": 3
}

RETRYABLE_ERRORS = (408, 429, 500, 502, 503, 504)


# --------------------------------------------------
# FALLBACK ANALYZER
# --------------------------------------------------

def fallback(persona, journey):
    """
    Rule-based analysis used when Gemini is unavailable.
    """

    findings = []

    for item in journey.get("accessibility", []):

        severity = item.get("severity", "Medium")

        if severity not in SEVERITY_SCORES:
            severity = "Medium"

        findings.append({
            "id": uuid.uuid4().hex[:8],
            "title": item.get(
                "title",
                "Accessibility issue"
            ),
            "persona": persona.get(
                "name",
                "Unknown"
            ),
            "category": item.get(
                "category",
                "Accessibility"
            ),
            "severity": severity,
            "step": item.get("step", 1),
            "evidence": item.get(
                "evidence",
                "Issue detected during browser testing."
            ),
            "impact": (
                "The observed condition may negatively "
                "affect the user's experience."
            ),
            "recommendation": item.get(
                "recommendation",
                "Review and resolve the identified issue."
            ),
            "priority_score": SEVERITY_SCORES[severity],
            "source": "Fallback"
        })

    # Detect unsuccessful browser journeys.

    if not journey.get("completed") and journey.get("errors"):

        findings.append({
            "id": uuid.uuid4().hex[:8],
            "title": "Automated journey did not complete",
            "persona": persona.get(
                "name",
                "Unknown"
            ),
            "category": "Test Execution",
            "severity": "High",
            "step": len(journey.get("steps", [])),
            "evidence": "; ".join(
                str(error)
                for error in journey["errors"]
            ),
            "impact": (
                "The intended task could not be verified "
                "because the automated journey failed."
            ),
            "recommendation": (
                "Investigate the browser execution error "
                "and rerun the journey."
            ),
            "priority_score": 9,
            "source": "Fallback"
        })

    return findings


# --------------------------------------------------
# GEMINI RESPONSE GENERATOR
# --------------------------------------------------

def generate_gemini_response(client, prompt):
    """
    Calls Gemini with automatic retries.
    Tries the primary model first, followed by an
    optional backup model.
    """

    primary_model = GEMINI_MODEL

    backup_model = os.getenv(
        "GEMINI_FALLBACK_MODEL",
        ""
    ).strip()

    models_to_try = [primary_model]

    if backup_model and backup_model != primary_model:
        models_to_try.append(backup_model)

    last_error = None

    for model in models_to_try:

        for attempt in range(3):

            try:

                logger.info(
                    "Calling Gemini model: %s | Attempt %d/3",
                    model,
                    attempt + 1
                )

                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json"
                    }
                )

                if not response.text:
                    raise RuntimeError(
                        "Gemini returned an empty response."
                    )

                logger.info(
                    "Gemini response received from model: %s",
                    model
                )

                return response, model

            except errors.APIError as exc:

                last_error = exc

                status_code = getattr(
                    exc,
                    "code",
                    getattr(exc, "status_code", None)
                )

                if status_code not in RETRYABLE_ERRORS:
                    raise

                if attempt < 2:

                    wait_seconds = 2 ** (attempt + 1)

                    logger.warning(
                        "Gemini HTTP %s. Retrying in %s seconds.",
                        status_code,
                        wait_seconds
                    )

                    time.sleep(wait_seconds)

            except Exception as exc:

                last_error = exc
                raise

        logger.warning(
            "Model %s failed after three attempts.",
            model
        )

    raise RuntimeError(
        f"All Gemini models failed. Last error: {last_error}"
    )


# --------------------------------------------------
# GEMINI UX ANALYSIS
# --------------------------------------------------

def analyze(persona, journey):
    """
    Main analysis function.

    1. Collects real browser testing evidence.
    2. Sends findings and persona information to Gemini.
    3. Generates improved UX recommendations.
    4. Returns structured findings.
    5. Uses fallback if Gemini is unavailable.
    """

    logger.info("======================================")
    logger.info("PERSONAUX ANALYSIS STARTED")
    logger.info("======================================")

    # Generate original evidence-based findings.

    original_findings = fallback(
        persona,
        journey
    )

    if not original_findings:

        logger.info(
            "No findings available for Gemini analysis."
        )

        return []

    # Verify API configuration.

    if not GEMINI_API_KEY:

        logger.error(
            "GEMINI_API_KEY is missing. Using fallback."
        )

        for finding in original_findings:
            finding["source"] = "Fallback - Missing API key"

        return original_findings

    client = None

    try:

        client = genai.Client(
            api_key=GEMINI_API_KEY
        )

        # Prepare browser journey information.

        analysis_input = {
            "persona": persona,

            "journey": {
                "completed": journey.get("completed", False),
                "status": journey.get("status", "unknown"),
                "url": journey.get("url", ""),
                "steps": journey.get("steps", []),
                "errors": journey.get("errors", []),
                "accessibility": journey.get(
                    "accessibility",
                    []
                )
            },

            "detected_findings": original_findings
        }

        # --------------------------------------------------
        # GEMINI PROMPT
        # --------------------------------------------------

        prompt = f"""
You are an expert UX researcher, accessibility specialist,
human-computer interaction analyst, and software quality engineer.

You are analyzing a real website browser journey performed
by an automated user persona.

PERSONA INFORMATION:

{json.dumps(persona, indent=2, ensure_ascii=False, default=str)}

BROWSER JOURNEY AND DETECTED FINDINGS:

{json.dumps(analysis_input, indent=2, ensure_ascii=False, default=str)}

YOUR OBJECTIVES:

1. Understand the persona's goals, abilities, limitations,
   experience level, and browsing behavior.

2. Analyze every detected UX and accessibility finding.

3. Explain the real impact of each issue on this particular persona.

4. Provide technically actionable developer recommendations.

5. Evaluate the severity of each issue based on user impact.

6. Calculate priority scores using:

   Critical = 12
   High = 9
   Medium = 6
   Low = 3

7. Identify the most appropriate improvement for each issue.

8. Consider whether an issue prevents the persona from
   completing the intended task.

9. Explain why the recommendation improves usability.

IMPORTANT RULES:

- Analyze the supplied evidence, not imaginary website behavior.
- Do not invent browser interactions.
- Do not invent accessibility violations.
- Do not remove any original finding.
- Preserve the number and ordering of findings.
- Preserve the original observed evidence.
- Do not claim a journey succeeded when it failed.
- Distinguish browser infrastructure failures from actual UX defects.
- Consider the persona's individual characteristics.
- Avoid generic recommendations.
- Recommendations should be practical and implementable.
- Do not introduce unsupported claims.

OUTPUT REQUIREMENTS:

Return ONLY valid JSON.

Use exactly this structure:

{{
    "findings": [
        {{
            "title": "Clear finding title",
            "severity": "High",
            "impact": "Detailed persona-specific impact",
            "recommendation": "Specific developer implementation",
            "priority_score": 9
        }}
    ]
}}

Return exactly {len(original_findings)} findings.
"""

        logger.info("--------------------------------------")
        logger.info("GEMINI ANALYSIS STARTED")
        logger.info("Model: %s", GEMINI_MODEL)
        logger.info(
            "Persona: %s",
            persona.get("name", "Unknown")
        )
        logger.info(
            "Input findings: %d",
            len(original_findings)
        )
        logger.info("--------------------------------------")

        # --------------------------------------------------
        # CALL GEMINI
        # --------------------------------------------------

        response, used_model = generate_gemini_response(
            client,
            prompt
        )

        logger.info(
            "GEMINI RESPONSE RECEIVED FROM: %s",
            used_model
        )

        # --------------------------------------------------
        # PARSE RESPONSE
        # --------------------------------------------------

        result = json.loads(response.text)

        ai_findings = result.get(
            "findings",
            []
        )

        if len(ai_findings) != len(original_findings):

            raise ValueError(
                "Gemini finding count mismatch. "
                f"Expected {len(original_findings)}, "
                f"received {len(ai_findings)}."
            )

        # --------------------------------------------------
        # VALIDATE AND BUILD FINAL FINDINGS
        # --------------------------------------------------

        final_findings = []

        for original, ai in zip(
            original_findings,
            ai_findings
        ):

            severity = ai.get(
                "severity",
                original["severity"]
            )

            if severity not in SEVERITY_SCORES:
                severity = original["severity"]

            final_finding = {
                **original,

                "title": (
                    ai.get("title")
                    or original["title"]
                ),

                "severity": severity,

                "impact": (
                    ai.get("impact")
                    or original["impact"]
                ),

                "recommendation": (
                    ai.get("recommendation")
                    or original["recommendation"]
                ),

                "priority_score": SEVERITY_SCORES[severity],

                "source": "Gemini AI",

                "ai_model": used_model
            }

            final_findings.append(
                final_finding
            )

        logger.info("======================================")
        logger.info("GEMINI ANALYSIS SUCCESSFUL")
        logger.info("Model: %s", used_model)
        logger.info(
            "Total analyzed findings: %d",
            len(final_findings)
        )
        logger.info("======================================")

        return final_findings

    # --------------------------------------------------
    # ERROR HANDLING
    # --------------------------------------------------

    except Exception as exc:

        logger.exception(
            "GEMINI ANALYSIS FAILED"
        )

        logger.warning(
            "Returning fallback findings."
        )

        for finding in original_findings:

            finding["source"] = (
                "Fallback - Gemini unavailable"
            )

            finding["ai_error"] = str(exc)

        return original_findings

    # --------------------------------------------------
    # CLEANUP
    # --------------------------------------------------

    finally:

        if client is not None:

            try:
                client.close()

            except Exception:
                logger.warning(
                    "Could not close Gemini client."
                )
