import { useEffect, useRef, useState } from "react";

import { fetchPrepReport } from "./api.js";
import "./App.css";

/** Roughly how long a run takes, from measured runs of 123s and 158s. */
const TYPICAL_SECONDS = 150;

function formatElapsed(seconds) {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

/**
 * The waiting state.
 *
 * A bare spinner would be the wrong call here: two and a half minutes of no
 * feedback reads as a frozen page, and someone will reload it. So this shows
 * a running clock, says plainly how long it usually takes, and names the
 * three agents so the wait is legible as work rather than a hang.
 *
 * The stage list is explicitly labelled as typical timing rather than live
 * progress, because the server reports no intermediate state - claiming to
 * know which agent is running would be inventing information.
 */
function LoadingPanel({ elapsedSeconds }) {
  const overrunning = elapsedSeconds > TYPICAL_SECONDS + 60;
  const stages = [
    { name: "Researching the company", startsAt: 0 },
    { name: "Drafting interview questions", startsAt: 60 },
    { name: "Tailoring resume bullets", startsAt: 105 },
  ];

  return (
    <section className="panel loading" aria-live="polite" aria-busy="true">
      <div className="loading-head">
        <span className="pulse" aria-hidden="true" />
        <h2>Preparing your report</h2>
      </div>

      <p className="elapsed" role="timer">
        <span className={overrunning ? "clock warn" : "clock"}>
          {formatElapsed(elapsedSeconds)}
        </span>
        <span className="elapsed-label">elapsed</span>
      </p>

      <p className="explain">
        This runs three AI agents in sequence and usually takes{" "}
        <strong>two to three minutes</strong>. It has not frozen - leave the tab
        open.
      </p>

      <ol className="stages">
        {stages.map((stage) => {
          const reached = elapsedSeconds >= stage.startsAt;
          return (
            <li key={stage.name} className={reached ? "stage reached" : "stage"}>
              <span className="stage-dot" aria-hidden="true" />
              {stage.name}
            </li>
          );
        })}
      </ol>
      <p className="stages-note">Stages shown at typical timings, not live progress.</p>

      {overrunning && (
        <p className="overrun">
          Taking longer than usual. Still waiting - the provider is sometimes slow.
        </p>
      )}
    </section>
  );
}

function BulletList({ items }) {
  if (!items?.length) return <p className="empty">Nothing reported.</p>;
  return (
    <ul className="bullets">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  );
}

function Report({ report }) {
  const { research, interview_questions: questions, resume_suggestions: resume } = report;

  return (
    <div className="report">
      <header className="report-head">
        <h2>{report.company}</h2>
        <p className="role">{report.role}</p>
      </header>

      <section className="panel">
        <h3>Company research</h3>
        <h4>What they do</h4>
        <BulletList items={research?.what_they_do} />
        <h4>Recent news</h4>
        <BulletList items={research?.recent_news} />
        <h4>What you should know</h4>
        <BulletList items={research?.what_a_candidate_should_know} />
        <h4>Talking points</h4>
        <BulletList items={research?.talking_points} />
      </section>

      <section className="panel">
        <h3>
          Likely interview questions
          <span className="count">{questions?.questions?.length ?? 0}</span>
        </h3>
        <ol className="qa">
          {(questions?.questions ?? []).map((q, index) => (
            <li key={index}>
              <p className="question">{q.question}</p>
              <p className="rationale">{q.rationale}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="panel">
        <h3>
          Resume suggestions
          <span className="count">{resume?.bullets?.length ?? 0}</span>
        </h3>
        <ol className="qa">
          {(resume?.bullets ?? []).map((b, index) => (
            <li key={index}>
              <p className="question">{b.bullet}</p>
              <p className="rationale">{b.rationale}</p>
            </li>
          ))}
        </ol>

        {resume?.gaps?.length > 0 && (
          <div className="gaps">
            <h4>Gaps in your experience</h4>
            <p className="gaps-note">
              The agent found no support for these in your resume, and said so
              rather than inventing it.
            </p>
            <ul className="bullets">
              {resume.gaps.map((gap, index) => (
                <li key={index}>{gap}</li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}

export default function App() {
  const [company, setCompany] = useState("");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("idle"); // idle | loading | done | error
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const abortRef = useRef(null);

  const loading = status === "loading";

  // Drive the elapsed clock only while a request is actually in flight.
  useEffect(() => {
    if (!loading) return undefined;
    setElapsedSeconds(0);
    const startedAt = Date.now();
    const id = setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [loading]);

  useEffect(() => () => abortRef.current?.abort(), []);

  function validate() {
    const errors = {};
    if (!company.trim()) errors.company = "Enter a company name.";
    if (!role.trim()) errors.role = "Enter a role.";
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (loading) return;
    if (!validate()) return;

    setStatus("loading");
    setError(null);
    setReport(null);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const result = await fetchPrepReport({
        company: company.trim(),
        role: role.trim(),
        signal: controller.signal,
      });
      setReport(result);
      setStatus("done");
    } catch (err) {
      if (err.name === "AbortError") return;
      setError(err);
      setStatus("error");
    } finally {
      abortRef.current = null;
    }
  }

  return (
    <div className="app">
      <header className="masthead">
        <h1>CrackedIt</h1>
        <p>
          Company research, likely interview questions, and resume bullets
          grounded in your actual resume.
        </p>
      </header>

      <form onSubmit={handleSubmit} noValidate>
        <div className="field">
          <label htmlFor="company">Company</label>
          <input
            id="company"
            name="company"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            placeholder="Zoho"
            disabled={loading}
            aria-invalid={Boolean(fieldErrors.company)}
            aria-describedby={fieldErrors.company ? "company-error" : undefined}
          />
          {fieldErrors.company && (
            <p className="field-error" id="company-error">
              {fieldErrors.company}
            </p>
          )}
        </div>

        <div className="field">
          <label htmlFor="role">Role</label>
          <input
            id="role"
            name="role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            placeholder="Backend Engineer"
            disabled={loading}
            aria-invalid={Boolean(fieldErrors.role)}
            aria-describedby={fieldErrors.role ? "role-error" : undefined}
          />
          {fieldErrors.role && (
            <p className="field-error" id="role-error">
              {fieldErrors.role}
            </p>
          )}
        </div>

        <button type="submit" disabled={loading}>
          {loading ? "Generating report..." : "Generate report"}
        </button>
      </form>

      {loading && <LoadingPanel elapsedSeconds={elapsedSeconds} />}

      {status === "error" && error && (
        <section className={`panel error kind-${error.kind}`} role="alert">
          <h2>{error.kind === "busy" ? "Already running" : "That did not work"}</h2>
          <p>{error.message}</p>
          {error.status && <p className="status-code">HTTP {error.status}</p>}
        </section>
      )}

      {status === "done" && report && <Report report={report} />}
    </div>
  );
}
