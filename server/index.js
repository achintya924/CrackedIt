/**
 * Express gateway in front of the CrackedIt FastAPI service.
 *
 * Phase 8a: forwards {company, role} to FastAPI and returns the response
 * unchanged, including error statuses.
 * Phase 8b: waits for FastAPI to be genuinely ready before accepting
 * connections, and records each successful run in MongoDB.
 *
 * It holds no pipeline logic. Everything it knows about a report is that it
 * came back from FastAPI and is worth keeping.
 */

import express from "express";
import axios from "axios";
import mongoose from "mongoose";

import {
  FASTAPI_READY_URL,
  FASTAPI_URL,
  HISTORY_PAGE_LIMIT,
  MONGODB_URI,
  PORT,
  SERVER_REQUEST_TIMEOUT_MS,
  UPSTREAM_TIMEOUT_MS,
} from "./config.js";
import { HISTORY_FIELDS, Run, connectToMongo, isConnected } from "./db.js";
import { waitForUpstream } from "./readiness.js";

/**
 * Resolved per request rather than captured at import time.
 *
 * config.js reads the environment once when it loads, which is right for
 * startup but makes the upstream target impossible to change afterwards -
 * including from a test that sets FASTAPI_URL and re-imports this module,
 * since config.js stays cached. Reading here keeps the config defaults while
 * letting the environment win at call time.
 */
const upstreamUrl = () => process.env.FASTAPI_URL ?? FASTAPI_URL;
const upstreamTimeout = () =>
  Number(process.env.UPSTREAM_TIMEOUT_MS ?? UPSTREAM_TIMEOUT_MS);

export const app = express();
app.use(express.json());

app.get("/health", (_req, res) => {
  res.json({
    status: "ok",
    upstream: FASTAPI_URL,
    mongo: isConnected() ? "connected" : "disconnected",
  });
});

/**
 * Persist a finished run.
 *
 * Awaited rather than fire-and-forget, but never allowed to fail the
 * request. The reasoning:
 *
 *   - Latency is not the deciding factor. A single insert is tens of
 *     milliseconds against a request that already took ~150 seconds - about
 *     0.03%. "Don't block" would be optimising something invisible.
 *   - Fire-and-forget's real cost is silence. A history feature that loses
 *     writes without anyone noticing is worse than one that is briefly slow,
 *     and the failure would surface later as missing rows with no cause.
 *   - But the report itself is expensive and already paid for. Throwing away
 *     two and a half minutes of work because Atlas hiccuped would be the
 *     worst outcome of the three.
 *
 * So: await it, log it, surface the outcome through the X-History-Id header,
 * and return the report regardless. The response body stays byte-identical
 * to FastAPI's, which is what Phase 8a promised and its tests assert.
 */
async function saveRun({ company, role, result, durationSeconds }) {
  if (!isConnected()) {
    console.warn("[gateway] mongo not connected - run not saved");
    return null;
  }

  try {
    const saved = await Run.create({
      company,
      role,
      durationSeconds,
      result: {
        research: result.research,
        interview_questions: result.interview_questions,
        resume_suggestions: result.resume_suggestions,
      },
    });
    console.log(`[gateway] saved run ${saved._id} (${company} / ${role})`);
    return saved._id.toString();
  } catch (error) {
    // Deliberately swallowed: the caller still gets their report.
    console.error(`[gateway] FAILED to save run history: ${error.message}`);
    return null;
  }
}

app.post("/api/prep-report", async (req, res) => {
  const started = Date.now();
  const { company, role } = req.body ?? {};
  console.log(
    `[gateway] -> forwarding company=${JSON.stringify(company)} role=${JSON.stringify(role)}`,
  );

  let upstream;
  try {
    upstream = await axios.post(upstreamUrl(), req.body ?? {}, {
      timeout: upstreamTimeout(),
      headers: { "Content-Type": "application/json" },
      // Treat every status as a real response rather than an exception, so a
      // 429 from FastAPI is forwarded as a 429 rather than swallowed into a
      // generic 500.
      validateStatus: () => true,
    });
  } catch (error) {
    const elapsed = ((Date.now() - started) / 1000).toFixed(1);

    if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") {
      console.error(`[gateway] upstream timed out after ${elapsed}s`);
      return res.status(504).json({
        detail: `The prep service did not respond within ${upstreamTimeout() / 1000}s.`,
      });
    }
    if (error.code === "ECONNREFUSED") {
      console.error(`[gateway] upstream refused connection at ${upstreamUrl()}`);
      return res.status(502).json({
        detail: `Could not reach the prep service at ${upstreamUrl()}. Is it running?`,
      });
    }
    console.error(`[gateway] upstream request failed: ${error.code ?? error.message}`);
    return res.status(502).json({
      detail: `Could not reach the prep service: ${error.code ?? "unknown error"}.`,
    });
  }

  const durationSeconds = Number(((Date.now() - started) / 1000).toFixed(1));
  console.log(`[gateway] <- ${upstream.status} from FastAPI in ${durationSeconds}s`);

  const retryAfter = upstream.headers?.["retry-after"];
  if (retryAfter) res.set("Retry-After", retryAfter);

  // Only successful reports are worth keeping; an error body is not history.
  if (upstream.status === 200 && upstream.data?.research) {
    const historyId = await saveRun({
      company: upstream.data.company ?? company,
      role: upstream.data.role ?? role,
      result: upstream.data,
      durationSeconds,
    });
    if (historyId) res.set("X-History-Id", historyId);
  }

  return res.status(upstream.status).json(upstream.data);
});

app.get("/api/history", async (_req, res) => {
  if (!isConnected()) {
    return res.status(503).json({ detail: "History is unavailable: no database connection." });
  }

  try {
    const runs = await Run.find({})
      .select(HISTORY_FIELDS)
      .sort({ createdAt: -1 })
      .limit(HISTORY_PAGE_LIMIT)
      .lean();

    return res.json({
      count: runs.length,
      runs: runs.map((run) => ({
        id: run._id.toString(),
        company: run.company,
        role: run.role,
        createdAt: run.createdAt,
        durationSeconds: run.durationSeconds,
      })),
    });
  } catch (error) {
    console.error(`[gateway] history listing failed: ${error.message}`);
    return res.status(500).json({ detail: "Could not list run history." });
  }
});

app.get("/api/history/:id", async (req, res) => {
  if (!isConnected()) {
    return res.status(503).json({ detail: "History is unavailable: no database connection." });
  }

  const { id } = req.params;
  // Guard before querying: an invalid ObjectId makes Mongoose throw a
  // CastError, which is a 400 from the caller's point of view, not a 500.
  if (!mongoose.Types.ObjectId.isValid(id)) {
    return res.status(400).json({ detail: `Not a valid run id: ${id}` });
  }

  try {
    const run = await Run.findById(id).lean();
    if (!run) {
      return res.status(404).json({ detail: `No run found with id ${id}` });
    }

    return res.json({
      id: run._id.toString(),
      company: run.company,
      role: run.role,
      createdAt: run.createdAt,
      durationSeconds: run.durationSeconds,
      research: run.result.research,
      interview_questions: run.result.interview_questions,
      resume_suggestions: run.result.resume_suggestions,
    });
  } catch (error) {
    console.error(`[gateway] history fetch failed: ${error.message}`);
    return res.status(500).json({ detail: "Could not fetch that run." });
  }
});

/**
 * Start only once the dependencies are genuinely available.
 *
 * FastAPI readiness gates listening entirely: accepting connections before
 * the upstream can serve them just converts a startup problem into a run of
 * confusing 502s. Mongo is treated as degradable instead - a gateway that
 * can still generate reports but not record them is more useful than one
 * that refuses to start.
 */
async function start() {
  const readiness = await waitForUpstream();
  if (!readiness.ready) {
    console.error(
      `[gateway] FastAPI never became ready at ${FASTAPI_READY_URL} ` +
        `after ${(readiness.waitedMs / 1000).toFixed(1)}s ` +
        `across ${readiness.attempts} attempts (last error: ${readiness.lastError}).`,
    );
    console.error("[gateway] refusing to start. Is the FastAPI service running?");
    process.exit(1);
  }

  if (MONGODB_URI) {
    try {
      await connectToMongo();
      console.log("[gateway] connected to MongoDB");
    } catch (error) {
      console.error(`[gateway] MongoDB connection failed: ${error.message}`);
      console.error("[gateway] starting anyway - reports will work, history will not");
    }
  } else {
    console.warn("[gateway] no MONGODB_URI/MONGODB_URL set - history disabled");
  }

  const server = app.listen(PORT, () => {
    console.log(`[gateway] listening on http://127.0.0.1:${PORT}`);
    console.log(`[gateway] forwarding to ${FASTAPI_URL}`);
    console.log(
      `[gateway] upstream timeout ${UPSTREAM_TIMEOUT_MS}ms | server request timeout ${SERVER_REQUEST_TIMEOUT_MS}ms`,
    );
  });
  server.requestTimeout = SERVER_REQUEST_TIMEOUT_MS;
}

if (process.env.NODE_ENV !== "test") {
  start();
}
