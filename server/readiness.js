/**
 * Upstream readiness probe.
 *
 * FastAPI imports CrewAI, torch and the embedding stack before it binds, so
 * there is a window where the process exists but the port is not yet
 * listening - and a further window where it listens but the app is still
 * mounting. Polling a real endpoint rather than checking the port covers
 * both: a 200 from /openapi.json means the app is genuinely serving.
 */

import {
  FASTAPI_READY_URL,
  READINESS_INTERVAL_MS,
  READINESS_TIMEOUT_MS,
} from "./config.js";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Poll until the upstream answers, or the timeout expires.
 *
 * @returns {Promise<{ready: boolean, waitedMs: number, attempts: number, lastError?: string}>}
 */
export async function waitForUpstream({
  url = FASTAPI_READY_URL,
  timeoutMs = READINESS_TIMEOUT_MS,
  intervalMs = READINESS_INTERVAL_MS,
  log = console.log,
} = {}) {
  const started = Date.now();
  let attempts = 0;
  let lastError = "no attempt made";

  log(`[gateway] waiting for FastAPI at ${url} (up to ${timeoutMs / 1000}s)...`);

  while (Date.now() - started < timeoutMs) {
    attempts += 1;
    try {
      // Bound each individual probe so one hung request cannot consume the
      // whole readiness window.
      const response = await fetch(url, {
        signal: AbortSignal.timeout(Math.min(intervalMs * 5, 5_000)),
      });
      if (response.ok) {
        const waitedMs = Date.now() - started;
        log(
          `[gateway] FastAPI ready after ${(waitedMs / 1000).toFixed(1)}s (${attempts} attempt${attempts === 1 ? "" : "s"})`,
        );
        return { ready: true, waitedMs, attempts };
      }
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error.cause?.code ?? error.code ?? error.name ?? error.message;
    }

    await sleep(intervalMs);
  }

  const waitedMs = Date.now() - started;
  return { ready: false, waitedMs, attempts, lastError };
}
