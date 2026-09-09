/**
 * UI tests against a stubbed fetch.
 *
 * Nothing here reaches Express, FastAPI or an LLM: global.fetch is replaced
 * per test, so the suite costs nothing and runs in seconds.
 */

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import App from "./App.jsx";

const REPORT = {
  company: "Zoho",
  role: "Backend Engineer",
  research: {
    company: "Zoho",
    what_they_do: ["Provides an integrated SaaS suite."],
    recent_news: ["Launched Zoho ERP in January 2026."],
    what_a_candidate_should_know: ["Hybrid-flexible work model."],
    talking_points: ["Ask about the ERP rollout."],
  },
  interview_questions: {
    company: "Zoho",
    role: "Backend Engineer",
    questions: [
      { question: "How would you index a multi-tenant table?", rationale: "Tests SQL depth." },
      { question: "Describe a cache you designed.", rationale: "Tests latency thinking." },
    ],
  },
  resume_suggestions: {
    company: "Zoho",
    role: "Backend Engineer",
    bullets: [
      {
        bullet: "Engineered a FastAPI data layer handling 270,000+ records.",
        rationale: "Matches their query-performance focus.",
      },
    ],
    gaps: [],
  },
};

/** Stub fetch with a status and body, optionally after a delay. */
function stubFetch({ status = 200, body = REPORT, delayMs = 0 } = {}) {
  const impl = vi.fn(
    () =>
      new Promise((resolve) => {
        const respond = () =>
          resolve({
            ok: status >= 200 && status < 300,
            status,
            json: async () => body,
          });
        if (delayMs) setTimeout(respond, delayMs);
        else respond();
      }),
  );
  global.fetch = impl;
  return impl;
}

async function submit(user, { company = "Zoho", role = "Backend Engineer" } = {}) {
  if (company) await user.type(screen.getByLabelText("Company"), company);
  if (role) await user.type(screen.getByLabelText("Role"), role);
  await user.click(screen.getByRole("button", { name: /generate report/i }));
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("form validation", () => {
  test("rejects an empty form without calling the API", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch();
    render(<App />);

    await user.click(screen.getByRole("button", { name: /generate report/i }));

    expect(screen.getByText("Enter a company name.")).toBeInTheDocument();
    expect(screen.getByText("Enter a role.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test("rejects whitespace-only input", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch();
    render(<App />);

    await submit(user, { company: "   ", role: "   " });

    expect(screen.getByText("Enter a company name.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test("rejects a missing role when the company is filled", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch();
    render(<App />);

    await user.type(screen.getByLabelText("Company"), "Zoho");
    await user.click(screen.getByRole("button", { name: /generate report/i }));

    expect(screen.getByText("Enter a role.")).toBeInTheDocument();
    expect(screen.queryByText("Enter a company name.")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test("trims values before sending them", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch();
    render(<App />);

    await submit(user, { company: "  Zoho  ", role: "  Backend Engineer  " });

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const sent = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(sent).toEqual({ company: "Zoho", role: "Backend Engineer" });
  });
});

describe("loading state", () => {
  test("shows the wait explanation and a running clock", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    // Must outlast the 65s advanced below, or the report arrives mid-test
    // and the timer unmounts.
    stubFetch({ delayMs: 600_000 });
    render(<App />);

    await submit(user);

    expect(await screen.findByText("Preparing your report")).toBeInTheDocument();
    expect(screen.getByText(/two to three minutes/i)).toBeInTheDocument();
    expect(screen.getByText(/has not frozen/i)).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("0:00");

    await vi.advanceTimersByTimeAsync(5_000);
    expect(screen.getByRole("timer")).toHaveTextContent("0:05");

    await vi.advanceTimersByTimeAsync(60_000);
    expect(screen.getByRole("timer")).toHaveTextContent("1:05");
  });

  test("disables the submit button and inputs while in flight", async () => {
    const user = userEvent.setup();
    stubFetch({ delayMs: 5_000 });
    render(<App />);

    await submit(user);

    const button = await screen.findByRole("button", { name: /generating report/i });
    expect(button).toBeDisabled();
    expect(screen.getByLabelText("Company")).toBeDisabled();
    expect(screen.getByLabelText("Role")).toBeDisabled();
  });

  test("a second click while loading does not fire a second request", async () => {
    const user = userEvent.setup();
    const fetchMock = stubFetch({ delayMs: 5_000 });
    render(<App />);

    await submit(user);
    const button = await screen.findByRole("button", { name: /generating report/i });
    await user.click(button).catch(() => {});

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  test("warns once the run overruns the typical window", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    stubFetch({ delayMs: 600_000 });
    render(<App />);

    await submit(user);
    expect(screen.queryByText(/taking longer than usual/i)).not.toBeInTheDocument();

    await vi.advanceTimersByTimeAsync(215_000);

    expect(screen.getByText(/taking longer than usual/i)).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("3:35");
  });
});

describe("error states", () => {
  test("429 from the gateway lock reads as 'already running', not a failure", async () => {
    const user = userEvent.setup();
    stubFetch({
      status: 429,
      body: { detail: "Another request is already processing, please retry shortly." },
    });
    render(<App />);

    await submit(user);

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Already running")).toBeInTheDocument();
    expect(within(alert).getByText(/only one runs at a time/i)).toBeInTheDocument();
  });

  test("429 from an upstream provider limit reads differently", async () => {
    const user = userEvent.setup();
    stubFetch({
      status: 429,
      body: { detail: "Upstream provider rate limit hit during crew." },
    });
    render(<App />);

    await submit(user);

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(/AI provider is rate limiting/i)).toBeInTheDocument();
  });

  test("502 explains the prep service is unreachable", async () => {
    const user = userEvent.setup();
    stubFetch({ status: 502, body: { detail: "Could not reach the prep service." } });
    render(<App />);

    await submit(user);

    expect(await screen.findByText(/FastAPI service is running/i)).toBeInTheDocument();
  });

  test("504 explains a timeout", async () => {
    const user = userEvent.setup();
    stubFetch({ status: 504, body: { detail: "did not respond within 300s" } });
    render(<App />);

    await submit(user);

    expect(await screen.findByText(/took too long and timed out/i)).toBeInTheDocument();
  });

  test("a network failure names the gateway rather than blaming the user", async () => {
    const user = userEvent.setup();
    global.fetch = vi.fn(() => Promise.reject(new TypeError("Failed to fetch")));
    render(<App />);

    await submit(user);

    expect(await screen.findByText(/Express gateway is running on port 3001/i)).toBeInTheDocument();
  });

  test("the form is usable again after an error", async () => {
    const user = userEvent.setup();
    stubFetch({ status: 502, body: { detail: "down" } });
    render(<App />);

    await submit(user);
    await screen.findByRole("alert");

    expect(screen.getByRole("button", { name: /generate report/i })).toBeEnabled();
    expect(screen.getByLabelText("Company")).toBeEnabled();
  });
});

describe("report rendering", () => {
  beforeEach(() => stubFetch());

  test("renders every research section", async () => {
    const user = userEvent.setup();
    render(<App />);

    await submit(user);

    expect(await screen.findByText("Company research")).toBeInTheDocument();
    expect(screen.getByText("Provides an integrated SaaS suite.")).toBeInTheDocument();
    expect(screen.getByText("Launched Zoho ERP in January 2026.")).toBeInTheDocument();
    expect(screen.getByText("Hybrid-flexible work model.")).toBeInTheDocument();
    expect(screen.getByText("Ask about the ERP rollout.")).toBeInTheDocument();
  });

  test("renders interview questions with their rationales", async () => {
    const user = userEvent.setup();
    render(<App />);

    await submit(user);

    expect(
      await screen.findByText("How would you index a multi-tenant table?"),
    ).toBeInTheDocument();
    expect(screen.getByText("Tests SQL depth.")).toBeInTheDocument();
    expect(screen.getByText("Describe a cache you designed.")).toBeInTheDocument();
  });

  test("renders resume bullets with their rationales", async () => {
    const user = userEvent.setup();
    render(<App />);

    await submit(user);

    expect(
      await screen.findByText("Engineered a FastAPI data layer handling 270,000+ records."),
    ).toBeInTheDocument();
    expect(screen.getByText("Matches their query-performance focus.")).toBeInTheDocument();
  });

  test("hides the gaps section when there are none", async () => {
    const user = userEvent.setup();
    render(<App />);

    await submit(user);

    await screen.findByText("Resume suggestions");
    expect(screen.queryByText("Gaps in your experience")).not.toBeInTheDocument();
  });

  test("shows gaps when the agent reported one", async () => {
    const user = userEvent.setup();
    stubFetch({
      body: {
        ...REPORT,
        resume_suggestions: {
          ...REPORT.resume_suggestions,
          gaps: ["No iOS/Swift development experience."],
        },
      },
    });
    render(<App />);

    await submit(user);

    expect(await screen.findByText("Gaps in your experience")).toBeInTheDocument();
    expect(screen.getByText("No iOS/Swift development experience.")).toBeInTheDocument();
  });

  test("the loading panel disappears once the report arrives", async () => {
    const user = userEvent.setup();
    render(<App />);

    await submit(user);

    await screen.findByText("Company research");
    expect(screen.queryByText("Preparing your report")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /generate report/i })).toBeEnabled();
  });
});
