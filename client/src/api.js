/**
 * Client for the Express gateway.
 *
 * Failures are translated into messages a person can act on. The gateway
 * already distinguishes its cases carefully - a 429 for a busy pipeline is a
 * genuinely different situation from a 502 - and flattening those into "some
 * thing went wrong" would throw away the work done to tell them apart.
 */

export class PrepError extends Error {
  constructor({ message, status = null, detail = null, kind = "unknown" }) {
    super(message);
    this.name = "PrepError";
    this.status = status;
    this.detail = detail;
    this.kind = kind;
  }
}

/** Turn a gateway response into a message worth showing someone. */
function describeFailure(status, detail) {
  const said = typeof detail === "string" ? detail : null;

  if (status === 429) {
    // Two different situations share this status: the gateway's own
    // single-flight lock, and an upstream provider rate limit passed through.
    const providerLimited = said?.toLowerCase().includes("provider");
    return {
      kind: providerLimited ? "provider-rate-limit" : "busy",
      message: providerLimited
        ? "The AI provider is rate limiting us right now. Wait a minute and try again."
        : "Another report is already being generated. Only one runs at a time - wait for it to finish, then try again.",
    };
  }

  if (status === 422) {
    return {
      kind: "validation",
      message: "The server rejected those details. Check the company and role and try again.",
    };
  }

  if (status === 504) {
    return {
      kind: "timeout",
      message: "The report took too long and timed out. This sometimes happens when the AI provider is slow - try again.",
    };
  }

  if (status === 502) {
    return {
      kind: "upstream-down",
      message: "The prep service is not reachable. Make sure the FastAPI service is running, then try again.",
    };
  }

  if (status === 503) {
    return {
      kind: "degraded",
      message: "The server is running but a dependency is unavailable. Try again shortly.",
    };
  }

  if (status === 500) {
    return {
      kind: "misconfigured",
      message: said
        ? `The server is misconfigured: ${said}`
        : "The server is misconfigured. Check its logs.",
    };
  }

  return {
    kind: "unknown",
    message: said ?? `The server returned an unexpected error (HTTP ${status}).`,
  };
}

/**
 * Request a prep report.
 *
 * @param {{company: string, role: string, signal?: AbortSignal}} params
 * @returns {Promise<object>} the report payload
 * @throws {PrepError}
 */
export async function fetchPrepReport({ company, role, signal }) {
  let response;
  try {
    response = await fetch("/api/prep-report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company, role }),
      signal,
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new PrepError({
      kind: "network",
      message:
        "Could not reach the server. Check that the Express gateway is running on port 3001.",
    });
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    // A non-JSON body is itself a symptom; keep going and report on status.
  }

  if (!response.ok) {
    const { kind, message } = describeFailure(response.status, body?.detail);
    throw new PrepError({ message, status: response.status, detail: body?.detail, kind });
  }

  return body;
}
