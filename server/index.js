/**
 * Express gateway in front of the CrackedIt FastAPI service.
 *
 * Phase 8a: transport only. It forwards {company, role} to FastAPI and
 * returns whatever comes back, unchanged - including error statuses. No
 * database, no view layer, and no logic that belongs to the pipeline.
 */

import express from "express";
import axios from "axios";

const PORT = Number(process.env.PORT ?? 3001);
const FASTAPI_URL =
  process.env.FASTAPI_URL ?? "http://127.0.0.1:8000/prep-report";

/**
 * A full prep run takes minutes: three agents, six LLM calls. Measured runs
 * have ranged from 123s to 158s, and a slow provider stretches that further.
 *
 * axios defaults to timeout: 0, meaning no timeout at all. That happens not
 * to truncate a slow run, but it also means a hung upstream would hold the
 * connection open forever, so the value is set explicitly rather than left
 * to a default that is easy to change underneath us.
 *
 * 300s rather than 180s: three minutes leaves only ~20s of headroom over an
 * observed 158s run, which is too thin to survive a slower day.
 */
const UPSTREAM_TIMEOUT_MS = Number(process.env.UPSTREAM_TIMEOUT_MS ?? 300_000);

/**
 * Node's http.Server enforces its own requestTimeout, which defaults to
 * 300_000ms. That is the ceiling on the INCOMING request, so it must outlast
 * the upstream call - otherwise Express kills the client connection while
 * FastAPI is still working and the caller sees a dropped socket instead of a
 * proper status. Keeping it above UPSTREAM_TIMEOUT_MS means axios always
 * gives up first, and the client always gets a real response.
 */
const SERVER_REQUEST_TIMEOUT_MS = Number(
  process.env.SERVER_REQUEST_TIMEOUT_MS ?? 360_000,
);

export const app = express();
app.use(express.json());

app.get("/health", (_req, res) => {
  res.json({ status: "ok", upstream: FASTAPI_URL });
});

app.post("/api/prep-report", async (req, res) => {
  const started = Date.now();
  const { company, role } = req.body ?? {};
  console.log(
    `[gateway] -> forwarding company=${JSON.stringify(company)} role=${JSON.stringify(role)}`,
  );

  try {
    const upstream = await axios.post(FASTAPI_URL, req.body ?? {}, {
      timeout: UPSTREAM_TIMEOUT_MS,
      headers: { "Content-Type": "application/json" },
      // Treat every status as a real response rather than an exception. This
      // is what makes error pass-through honest: a 429 from FastAPI is
      // forwarded as a 429, not swallowed into a generic 500.
      validateStatus: () => true,
    });

    const elapsed = ((Date.now() - started) / 1000).toFixed(1);
    console.log(`[gateway] <- ${upstream.status} from FastAPI in ${elapsed}s`);

    // Carry Retry-After through: FastAPI sets it when a provider rate limit
    // says how long to wait, and that is useless to the client if dropped.
    const retryAfter = upstream.headers?.["retry-after"];
    if (retryAfter) res.set("Retry-After", retryAfter);

    return res.status(upstream.status).json(upstream.data);
  } catch (error) {
    // Only genuine transport failures reach here, since every HTTP status is
    // accepted above.
    const elapsed = ((Date.now() - started) / 1000).toFixed(1);

    if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") {
      console.error(`[gateway] upstream timed out after ${elapsed}s`);
      return res.status(504).json({
        detail: `The prep service did not respond within ${
          UPSTREAM_TIMEOUT_MS / 1000
        }s.`,
      });
    }

    if (error.code === "ECONNREFUSED") {
      console.error(`[gateway] upstream refused connection at ${FASTAPI_URL}`);
      return res.status(502).json({
        detail: `Could not reach the prep service at ${FASTAPI_URL}. Is it running?`,
      });
    }

    console.error(`[gateway] upstream request failed: ${error.code ?? error.message}`);
    return res.status(502).json({
      detail: `Could not reach the prep service: ${error.code ?? "unknown error"}.`,
    });
  }
});

// Only listen when run directly, so tests can import `app` without binding a
// port.
if (process.env.NODE_ENV !== "test") {
  const server = app.listen(PORT, () => {
    console.log(`[gateway] listening on http://127.0.0.1:${PORT}`);
    console.log(`[gateway] forwarding to ${FASTAPI_URL}`);
    console.log(
      `[gateway] upstream timeout ${UPSTREAM_TIMEOUT_MS}ms | server request timeout ${SERVER_REQUEST_TIMEOUT_MS}ms`,
    );
  });
  server.requestTimeout = SERVER_REQUEST_TIMEOUT_MS;
}
