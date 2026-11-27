# PersonaUX AI — Persona-based UX Testing Agent

PersonaUX AI runs real Playwright journeys through a demo storefront, captures screenshot evidence, checks accessibility signals, and produces prioritized UX findings for review.

## Implemented capabilities

- Three persona profiles with distinct abilities and behavior descriptions.
- Real Chromium checkout journey with per-step screenshots, timestamps, completion state, duration, and technical error capture.
- Evidence-linked UX findings with severity, priority, impact, and suggested remediation. Gemini is used when configured; deterministic rules keep the demo usable without an API key.
- Accessibility checks for form labels, image alternative text, accessible names, keyboard tab-order exclusions, and estimated text contrast against WCAG AA thresholds.
- Persistent run history and UX lead accept/reject review decisions.
- Cross-run persona leaderboard, journey step friction/abandonment heatmap, before/after comparison, CSV findings export, and Jira-shaped JSON issue export.

> The demo storefront intentionally contains UX/accessibility defects for testing. The accessibility checker is a lightweight automated signal checker, not a complete WCAG conformance audit. The Jira export is an issue payload template; configure your Jira project key and map fields before importing into a live Jira project.

## Requirements

- Python 3.10+
- Node.js 18+
- Playwright Chromium browser

## Windows setup

Extract the ZIP and open the `PersonaUX-AI-Hackathon` folder in VS Code. Open two PowerShell terminals.

### Terminal 1 — Backend

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uvicorn app.main:app --reload --port 8000
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Terminal 2 — Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. API docs are at http://localhost:8000/docs and the demo storefront is at http://localhost:8000/demo.

### Optional Gemini analysis

Set these values in `backend/.env`, then restart the backend:

```text
GEMINI_API_KEY=YOUR_KEY
GEMINI_MODEL=gemini-2.5-flash
```

Without a key, deterministic fallback analysis is used. Do not commit `.env` or share API keys.

## Demo flow

1. Click **Run UX Test**. Three Playwright browser contexts execute the checkout journey.
2. Select each persona and inspect the step-by-step screenshot replay.
3. Review UX findings, evidence, severity, and suggested fixes.
4. Accept or reject findings. Decisions are stored and restored after refresh.
5. Inspect the leaderboard, step heatmap, and saved run history.
6. For a version comparison, run the same demo flow against the before build, update `DEMO_URL` in `backend/.env` to the after build (the journey controls must keep the same accessible names), restart the backend, and run again. Select the two runs in Before / After Comparison.
7. Export findings as CSV or a Jira-shaped JSON payload.

## API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Backend health |
| `GET /api/personas` | Persona library |
| `POST /api/run-test` | Execute all persona journeys |
| `GET /api/runs` / `GET /api/runs/{run_id}` | Run history and report detail |
| `POST /api/review` / `GET /api/reviews` | Persist and retrieve finding decisions |
| `GET /api/leaderboard` | Aggregated persona metrics |
| `GET /api/heatmap` | Step-level visits, findings, and abandonments |
| `GET /api/compare?before=ID&after=ID` | Compare two saved runs and their target URLs |
| `GET /api/export/findings.csv?run_id=ID` | CSV export |
| `GET /api/export/jira.json?run_id=ID` | Jira issue payload export |

## Data and privacy

Run reports, screenshots, and review decisions are stored locally under `backend/data/`. The `.env` file is local configuration and must remain private.


## Live website testing

1. Start the backend and frontend using the Windows instructions below.
2. In the dashboard, enter a public `https://` or `http://` website URL in **Website URL to test**.
3. Click **Run UX Test**. Leave the field blank to run the built-in demo storefront.
4. Open the persona journey results to review screenshots, observations, and findings.

Live-site mode is intentionally read-only. It opens the homepage, performs a small number of safe same-origin navigation interactions, and scans the pages it visits. It does not submit forms, sign in, make purchases, book appointments, delete content, or perform other irreversible actions. Sites protected by CAPTCHA, authentication, bot protection, or unusual navigation may limit the exploration.

For safety, local/private network targets are blocked except the configured local demo URL. Only test websites you own or are authorized to assess.

## Comparison with specialist tools

The dashboard includes a capability-coverage guide for Lighthouse, axe-core, and WAVE. This is a scope comparison, not a claim that those external tools have been executed against the target website. PersonaUX currently runs its own heuristic accessibility checks and persona-oriented read-only exploration. It does not yet run Lighthouse performance audits, the axe-core rule engine, or WAVE's visual evaluation. Use those specialist tools as complementary checks; do not interpret the comparison table as measured competitor results.

## Current live-site limitations

- Generic exploration is deliberately limited to a few visible, same-origin controls; it is not a full crawler or a guaranteed completion of signup/checkout workflows.
- Authentication, CAPTCHA, bot detection, client-side routing, and consent screens can prevent exploration.
- Accessibility results are automated heuristics and need manual verification; they are not a formal WCAG conformance certification.
