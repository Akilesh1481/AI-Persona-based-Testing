
import { useEffect, useMemo, useState } from "react";
import axios from "axios";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";
const client = axios.create({ baseURL: API, timeout: 120000 });

export default function App() {
  const [results, setResults] = useState([]);
  const [targetUrl, setTargetUrl] = useState("");
  const [selected, setSelected] = useState(null);
  const [runId, setRunId] = useState("");
  const [runs, setRuns] = useState([]);
  const [reviews, setReviews] = useState({});
  const [reviewLoading, setReviewLoading] = useState({});
  const [loading, setLoading] = useState(false);

  // Controls when UX results are displayed
  const [hasRun, setHasRun] = useState(false);

  const [msg, setMsg] = useState(
    "Ready. Click Run UX Test to start your first analysis."
  );

  const [leaderboard, setLeaderboard] = useState([]);
  const [heatmap, setHeatmap] = useState([]);
  const [beforeId, setBeforeId] = useState("");
  const [afterId, setAfterId] = useState("");
  const [comparison, setComparison] = useState(null);
  const [compareLoading, setCompareLoading] = useState(false);

  // Load saved project metadata without displaying an old report
  async function refreshData() {
    try {
      const [runRes, reviewRes, leaderRes, heatRes] =
        await Promise.all([
          client.get("/api/runs"),
          client.get("/api/reviews"),
          client.get("/api/leaderboard"),
          client.get("/api/heatmap")
        ]);

      setRuns(runRes.data);

      setReviews(
        Object.fromEntries(
          reviewRes.data.map(x => [x.finding_id, x.decision])
        )
      );

      setLeaderboard(leaderRes.data);
      setHeatmap(heatRes.data);

      if (runRes.data.length) {
        setBeforeId(prev => prev || runRes.data.at(-1).id);
        setAfterId(prev => prev || runRes.data[0].id);
      }

      setMsg(
        "Project data loaded. Click Run UX Test to generate your UX report."
      );

    } catch (e) {
      console.error(e);
      setMsg(
        "Could not connect to the backend. Start the FastAPI server and refresh this page."
      );
    }
  }

  // Load a particular saved run only when the user selects it
  async function loadRun(id) {
    try {
      setLoading(true);

      const r = await client.get(`/api/runs/${id}`);

      setRunId(id);
      setResults(r.data.results || []);
      setSelected(r.data.results?.[0] || null);

      setHasRun(true);
      setComparison(null);

      setMsg(`Loaded saved UX report: ${id}`);

    } catch (e) {
      console.error(e);
      setMsg("Could not load the selected saved run.");
    } finally {
      setLoading(false);
    }
  }

  // Initial page load: fetch metadata only
  useEffect(() => {
    refreshData();
  }, []);

  // Execute UX test
  async function run() {
    setLoading(true);

    // Hide old results while the new test is running
    setHasRun(false);
    setResults([]);
    setSelected(null);
    setRunId("");
    setComparison(null);

    setMsg("Running read-only browser journeys for all three personas...");

    try {
      const r = await client.post("/api/run-test", {
        target_url: targetUrl.trim() || null
      });

      // Refresh saved project information
      await refreshData();

      // Display the newly generated results
      setRunId(r.data.run_id);
      setResults(r.data.results || []);
      setSelected(r.data.results?.[0] || null);

      // Allow results to appear only after successful execution
      setHasRun(true);

      setMsg(
        `Run completed: ${r.data.summary.completed}/${r.data.summary.personas} journeys completed; ${r.data.summary.findings} findings generated.`
      );

    } catch (e) {
      console.error(e);

      setHasRun(false);
      setResults([]);
      setSelected(null);

      setMsg(
        e.response?.data?.detail ||
        "Test failed. Check the backend terminal for the browser-runner error."
      );

    } finally {
      setLoading(false);
    }
  }

  // Review findings
  async function review(f, decision) {
    if (reviews[f.id] || reviewLoading[f.id]) return;

    setReviewLoading(p => ({
      ...p,
      [f.id]: true
    }));

    try {
      await client.post("/api/review", {
        finding_id: f.id,
        decision,
        reviewer: "UX / QA Lead"
      });

      setReviews(p => ({
        ...p,
        [f.id]: decision
      }));

      setMsg(`Review saved: ${decision} — ${f.title}`);

      const r = await client.get("/api/reviews");

      setReviews(
        Object.fromEntries(
          r.data.map(x => [x.finding_id, x.decision])
        )
      );

    } catch (e) {
      console.error(e);
      setMsg(
        e.response?.data?.detail ||
        "Could not save this review."
      );

    } finally {
      setReviewLoading(p => ({
        ...p,
        [f.id]: false
      }));
    }
  }

  // Compare two saved runs
  async function compareRuns() {
    if (!beforeId || !afterId || beforeId === afterId) {
      setMsg("Choose two different saved runs to compare.");
      return;
    }

    setCompareLoading(true);

    try {
      const r = await client.get("/api/compare", {
        params: {
          before: beforeId,
          after: afterId
        }
      });

      setComparison(r.data);

    } catch (e) {
      setMsg(
        e.response?.data?.detail ||
        "Comparison failed."
      );

    } finally {
      setCompareLoading(false);
    }
  }

  // Calculate report statistics
  const findings = useMemo(
    () => results.flatMap(x => x.findings || []),
    [results]
  );

  const high = findings.filter(
    x => ["High", "Critical"].includes(x.severity)
  ).length;

  const accepted = findings.filter(
    f => reviews[f.id] === "accepted"
  ).length;

  const rejected = findings.filter(
    f => reviews[f.id] === "rejected"
  ).length;

  const completed = results.filter(
    x => x.completed
  ).length;

  const pending = findings.length - accepted - rejected;

  const downloadUrl =
    `${API}/api/export/findings.csv${runId ? `?run_id=${runId}` : ""}`;

  const jiraUrl =
    `${API}/api/export/jira.json${runId ? `?run_id=${runId}` : ""}`;

  return (
    <div className="app">

      {/* HEADER */}
      <header>
        <div>
          <div className="brand">PersonaUX AI</div>
          <div className="sub">
            AI-powered persona-based UX testing agent
          </div>
        </div>

        <div className="headerActions">
          <a
            href={`${API}/docs`}
            target="_blank"
            rel="noreferrer"
          >
            API Docs ↗
          </a>

          <button
            className="run"
            onClick={run}
            disabled={loading}
          >
            {loading
              ? "Running browser tests..."
              : "Run UX Test"}
          </button>
        </div>
      </header>

      <main>

        {/* HERO */}
        <section className="hero">
          <div>
            <span className="pill">
              PERSONA-DRIVEN UX INTELLIGENCE
            </span>

            <h1>
              Find the friction before your users do.
            </h1>

            <p>
              Test a public website with three simulated user personas,
              inspect accessibility barriers, replay screenshots, and
              prioritize evidence-backed findings.
            </p>
            <label className="targetUrlField">
              Website URL to test
              <input
                type="url"
                value={targetUrl}
                onChange={e => setTargetUrl(e.target.value)}
                placeholder="https://example.com (leave blank for built-in demo)"
                aria-label="Website URL to test"
              />
            </label>
            <small className="targetHint">
              Public websites only. Exploration is read-only: forms are not submitted and purchases are not made.
            </small>
          </div>

          <div className="heroCard">
            <b>{hasRun ? results.length : "—"}</b>
            <span>Personas in this report</span>

            <b>{hasRun ? findings.length : "—"}</b>
            <span>Findings in this report</span>
          </div>
        </section>

        {/* STATUS MESSAGE */}
        {msg && (
          <div className="notice" role="status">
            {msg}
          </div>
        )}

        {/* LOADING */}
        {loading && (
          <div className="notice">
            Please wait. PersonaUX AI is executing browser journeys
            and analyzing the results...
          </div>
        )}

        {/* TOOL COVERAGE: transparent scope comparison, not fabricated benchmark results */}
        <section className="card toolCoverage">
          <h2>How PersonaUX AI complements existing testing tools</h2>
          <p>
            Coverage comparison only — Lighthouse, axe-core, and WAVE are not executed by this project yet.
            Use them alongside PersonaUX for independent performance and accessibility audits.
          </p>
          <div className="tableWrap">
            <table>
              <thead><tr><th>Capability</th><th>PersonaUX AI</th><th>Lighthouse</th><th>axe-core</th><th>WAVE</th></tr></thead>
              <tbody>
                <tr><td>Persona-based task exploration</td><td>Yes</td><td>No</td><td>No</td><td>No</td></tr>
                <tr><td>Journey screenshots and replay steps</td><td>Yes</td><td>Limited report</td><td>No</td><td>No</td></tr>
                <tr><td>Automated accessibility checks</td><td>Built-in checks</td><td>Yes</td><td>Yes</td><td>Yes</td></tr>
                <tr><td>Performance metrics (Core Web Vitals / lab)</td><td>No</td><td>Yes</td><td>No</td><td>No</td></tr>
                <tr><td>Visual accessibility annotations</td><td>No</td><td>No</td><td>No</td><td>Yes</td></tr>
                <tr><td>Persona-specific usability friction</td><td>Yes, exploratory</td><td>No</td><td>No</td><td>No</td></tr>
              </tbody>
            </table>
          </div>
          <small>PersonaUX is a complementary exploratory layer, not a replacement for specialist audits. “Yes” describes tool capability, not a benchmark result on your target site.</small>
        </section>

        {/* INITIAL EMPTY STATE */}
        {!hasRun && !loading && (
          <section className="card empty">
            <h2>Ready to test your application</h2>

            <p>
              Your UX analysis report will appear here after you
              execute the Run UX Test operation.
            </p>

            <p>
              The test will explore the selected website with all three
              personas, inspect accessibility, capture screenshots, and
              generate prioritized UX findings. Leave the URL blank to
              test the built-in demo storefront.
            </p>

            <button
              className="run"
              onClick={run}
              disabled={loading}
            >
              Run UX Test
            </button>
          </section>
        )}

        {/* ALL RESULTS ARE DISPLAYED ONLY AFTER A SUCCESSFUL RUN */}
        {hasRun && (
          <>

            {results.some(x => x.execution_mode === "read_only_generic") && (
              <div className="notice">
                Read-only exploration completed. This verifies page access and safe navigation only;
                it does not claim that signup, checkout, or another business task was completed.
              </div>
            )}

            {/* MAIN STATISTICS */}
            <section className="stats">
              <div>
                Personas Tested
                <b>{results.length}</b>
              </div>

              <div>
                {results.some(x => x.execution_mode === "read_only_generic")
                  ? "Explorations Completed"
                  : "Journeys Completed"}
                <b>{completed}/{results.length}</b>
              </div>

              <div>
                UX Findings
                <b>{findings.length}</b>
              </div>

              <div>
                High Priority
                <b>{high}</b>
              </div>
            </section>

            {/* REVIEW STATISTICS */}
            <section className="stats review-stats">
              <div>
                Accepted
                <b>{accepted}</b>
              </div>

              <div>
                Rejected
                <b>{rejected}</b>
              </div>

              <div>
                Pending Review
                <b>{pending}</b>
              </div>

              <div>
                Saved Runs
                <b>{runs.length}</b>
              </div>
            </section>

            {/* PERSONA LEADERBOARD */}
            <section className="card analytics">
              <div className="sectionHeading">
                <div>
                  <span className="pill">ANALYTICS</span>
                  <h2>Persona leaderboard</h2>
                  <p>Aggregated from all saved runs.</p>
                </div>
              </div>

              {leaderboard.length ? (
                <div className="tableWrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Persona</th>
                        <th>Runs</th>
                        <th>Completion</th>
                        <th>Findings</th>
                        <th>High priority</th>
                        <th>Avg. duration</th>
                      </tr>
                    </thead>

                    <tbody>
                      {leaderboard.map(x => (
                        <tr key={x.persona}>
                          <td>{x.persona}</td>
                          <td>{x.runs}</td>
                          <td>{x.completion_rate}%</td>
                          <td>{x.findings}</td>
                          <td>{x.high_priority}</td>
                          <td>{x.avg_duration}s</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="muted">
                  Leaderboard appears after the first run.
                </p>
              )}
            </section>

            {/* JOURNEY HEATMAP */}
            <section className="card analytics">
              <div className="sectionHeading">
                <div>
                  <span className="pill">JOURNEY ANALYTICS</span>
                  <h2>Abandonment & friction heatmap</h2>

                  <p>
                    Step-level counts from saved journey evidence.
                    Color intensity increases with issues and abandonments.
                  </p>
                </div>
              </div>

              {heatmap.length ? (
                <div className="heatmap">
                  {heatmap.map(x => {
                    const score =
                      x.issues + x.abandonments * 2;

                    return (
                      <div
                        className="heatCell"
                        key={x.step}
                        style={{
                          background:
                            score >= 4
                              ? "#7f1d1d"
                              : score >= 2
                              ? "#713f12"
                              : "#123c2b"
                        }}
                      >
                        <b>
                          Step {x.step}: {x.label}
                        </b>

                        <span>
                          {x.visits} visits · {x.issues} linked findings ·
                          {" "}{x.abandonments} abandonments
                        </span>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="muted">
                  No journey activity recorded yet.
                </p>
              )}
            </section>

            {/* BEFORE / AFTER COMPARISON */}
            <section className="card analytics">
              <div className="sectionHeading">
                <div>
                  <span className="pill">RELEASE QUALITY</span>
                  <h2>Before / after comparison</h2>

                  <p>
                    Compare two saved runs to see whether quality
                    metrics improved.
                  </p>
                </div>
              </div>

              <div className="compareControls">
                <label>
                  Before

                  <select
                    value={beforeId}
                    onChange={e => setBeforeId(e.target.value)}
                  >
                    <option value="">Select run</option>

                    {runs.map(r => (
                      <option key={r.id} value={r.id}>
                        {r.id} · {new Date(r.created_at).toLocaleString()}
                        {" · "}{r.target_url || "Demo app"}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  After

                  <select
                    value={afterId}
                    onChange={e => setAfterId(e.target.value)}
                  >
                    <option value="">Select run</option>

                    {runs.map(r => (
                      <option key={r.id} value={r.id}>
                        {r.id} · {new Date(r.created_at).toLocaleString()}
                        {" · "}{r.target_url || "Demo app"}
                      </option>
                    ))}
                  </select>
                </label>

                <button
                  onClick={compareRuns}
                  disabled={compareLoading || !runs.length}
                >
                  {compareLoading
                    ? "Comparing..."
                    : "Compare runs"}
                </button>
              </div>

              {comparison && (
                <div className="compareGrid">
                  {[
                    "completion_rate",
                    "findings",
                    "high_priority",
                    "accessibility_findings"
                  ].map(k => (
                    <div key={k}>
                      <span>{k.replaceAll("_", " ")}</span>

                      <b>
                        {comparison.before[k]} → {comparison.after[k]}
                      </b>

                      <small>
                        Change: {comparison.delta[k] > 0 ? "+" : ""}
                        {comparison.delta[k]}
                        {k === "completion_rate" ? " pp" : ""}
                      </small>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* EXPORTS */}
            <section className="card analytics">
              <div className="sectionHeading">
                <div>
                  <span className="pill">EXPORTS</span>
                  <h2>Take findings into your workflow</h2>

                  <p>
                    Download the selected report as CSV or a
                    Jira-compatible issue payload.
                  </p>
                </div>

                <div className="exportLinks">
                  <a href={downloadUrl}>
                    Export findings CSV ↗
                  </a>

                  <a
                    href={jiraUrl}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Jira JSON ↗
                  </a>
                </div>
              </div>
            </section>

            {/* RUN HISTORY */}
            <section className="card analytics">
              <div className="sectionHeading">
                <div>
                  <span className="pill">RUN HISTORY</span>
                  <h2>Saved test runs</h2>
                </div>
              </div>

              <div className="history">
                {runs.slice(0, 8).map(r => (
                  <button
                    key={r.id}
                    className={
                      r.id === runId
                        ? "historyItem active"
                        : "historyItem"
                    }
                    onClick={() => loadRun(r.id)}
                  >
                    <b>{r.id}</b>

                    <span>
                      {new Date(r.created_at).toLocaleString()} ·
                      {" "}{r.completed} completed ·
                      {" "}{r.findings} findings ·
                      {" "}{r.target_url || "Demo app"}
                    </span>
                  </button>
                ))}
              </div>
            </section>

            {/* PERSONAS AND JOURNEY REPLAY */}
            <section className="layout">

              <aside>
                <h2>Personas</h2>

                {results.length ? (
                  results.map(x => (
                    <div
                      className={`persona ${
                        selected?.persona.id === x.persona.id
                          ? "active"
                          : ""
                      }`}
                      onClick={() => setSelected(x)}
                      key={x.persona.id}
                      role="button"
                      tabIndex={0}
                      onKeyDown={e => {
                        if (e.key === "Enter" || e.key === " ") {
                          setSelected(x);
                        }
                      }}
                    >
                      <div className="avatar">
                        {x.persona.name[0]}
                      </div>

                      <div>
                        <b>{x.persona.name}</b>

                        <span>
                          {x.findings?.length || 0} findings ·
                          {" "}{x.completed ? "Completed" : "Incomplete"}
                        </span>
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="muted">
                    No persona results in this run.
                  </p>
                )}
              </aside>

              <section className="content">

                {!selected ? (
                  <div className="empty">
                    <h2>No persona selected</h2>
                    <p>
                      Select a persona to inspect the journey results.
                    </p>
                  </div>
                ) : (
                  <>

                    {/* PERSONA REPLAY */}
                    <div className="card">
                      <div className="title">
                        <div>
                          <span className="pill">
                            PERSONA REPLAY
                          </span>

                          <h2>{selected.persona.name}</h2>

                          <p>{selected.persona.goal}</p>

                          <p className="muted">
                            {selected.status} ·
                            {" "}{selected.duration_seconds ?? "—"}s ·
                            {" "}{selected.steps.length} recorded steps
                          </p>
                        </div>

                        <a
                          href={`${API}/demo`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Open Demo ↗
                        </a>
                      </div>

                      <div className="personaMeta">
                        <b>Abilities:</b>{" "}
                        {Object.entries(
                          selected.persona.abilities || {}
                        ).map(([k, v]) => `${k}: ${v}`).join(" · ")}

                        <br />

                        <b>Behavior:</b>{" "}
                        {(selected.persona.behaviors || []).join(" · ")}
                      </div>

                      {selected.steps.map(s => (
                        <div className="step" key={s.step}>
                          <div className="num">
                            {s.step}
                          </div>

                          <div className="stepbody">
                            <b>
                              {s.action} — {s.target}
                            </b>

                            {s.observation && (
                              <p className="obs">
                                {s.observation}
                              </p>
                            )}

                            <img
                              src={`${API}${s.screenshot}`}
                              alt={`Screenshot evidence for step ${s.step}: ${s.target}`}
                              loading="lazy"
                            />
                          </div>
                        </div>
                      ))}

                      {!!selected.errors?.length && (
                        <div className="errorEvidence">
                          <b>Journey errors</b>

                          {selected.errors.map((e, i) => (
                            <p key={i}>{e}</p>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* UX FINDINGS */}
                    <div className="card">
                      <span className="pill">
                        FINDINGS & REVIEW
                      </span>

                      <h2>UX Findings</h2>

                      {(selected.findings || []).length ? (
                        selected.findings.map(f => {
                          const status = reviews[f.id];
                          const saving = reviewLoading[f.id];

                          return (
                            <div className="finding" key={f.id}>
                              <div className="fhead">
                                <div>
                                  <span
                                    className={`sev ${String(
                                      f.severity
                                    ).toLowerCase()}`}
                                  >
                                    {f.severity}
                                  </span>

                                  <h3>{f.title}</h3>
                                </div>

                                <span>
                                  Priority {f.priority_score}
                                </span>
                              </div>

                              <div className="grid">
                                <div>
                                  <b>Category</b>
                                  <p>{f.category}</p>
                                </div>

                                <div>
                                  <b>Journey step(s)</b>
                                  <p>{(f.steps || [f.step]).join(", ")}</p>
                                </div>

                                <div>
                                  <b>Affected elements</b>
                                  <p>{f.affected_count || 1}</p>
                                </div>

                                <div>
                                  <b>Evidence</b>
                                  <p>{f.evidence}</p>
                                  {!!f.examples?.length && (
                                    <small>Examples: {f.examples.join(", ")}</small>
                                  )}
                                  {!!f.pages?.length && (
                                    <small>Pages: {f.pages.join(" · ")}</small>
                                  )}
                                </div>

                                <div>
                                  <b>Impact</b>
                                  <p>{f.impact}</p>
                                </div>
                              </div>

                              <div className="fix">
                                <b>Suggested fix</b>
                                <p>{f.recommendation}</p>
                              </div>

                              <div className="actions">
                                <button
                                  onClick={() => review(f, "accepted")}
                                  disabled={!!status || saving}
                                >
                                  {saving
                                    ? "Saving..."
                                    : status === "accepted"
                                    ? "✓ Accepted"
                                    : "✓ Accept finding"}
                                </button>

                                <button
                                  onClick={() => review(f, "rejected")}
                                  disabled={!!status || saving}
                                >
                                  {saving
                                    ? "Saving..."
                                    : status === "rejected"
                                    ? "✕ Rejected"
                                    : "✕ Reject"}
                                </button>
                              </div>

                              {status && (
                                <div
                                  className={`review-status ${status}`}
                                >
                                  {status === "accepted"
                                    ? "Accepted and saved"
                                    : "Rejected and saved"}
                                </div>
                              )}
                            </div>
                          );
                        })
                      ) : (
                        <p className="muted">
                          No findings were generated for this
                          persona in the selected run.
                        </p>
                      )}
                    </div>

                  </>
                )}

              </section>
            </section>

          </>
        )}

      </main>
    </div>
  );
}
