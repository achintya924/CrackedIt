/**
 * Environment and configuration for the gateway.
 *
 * Loaded through Node's built-in process.loadEnvFile rather than the dotenv
 * package, which Node 21.7+ makes unnecessary.
 */

import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ENV_FILE = path.join(HERE, ".env");

if (existsSync(ENV_FILE)) {
  process.loadEnvFile(ENV_FILE);
}

export const PORT = Number(process.env.PORT ?? 3001);

export const FASTAPI_URL =
  process.env.FASTAPI_URL ?? "http://127.0.0.1:8000/prep-report";

/**
 * Readiness probe target. FastAPI always serves /openapi.json, it is cheap,
 * and it returns JSON rather than the HTML that /docs would - so a 200 here
 * means the app is genuinely mounted, not merely that the port is bound.
 */
export const FASTAPI_READY_URL =
  process.env.FASTAPI_READY_URL ?? new URL("/openapi.json", FASTAPI_URL).toString();

/** FastAPI imports CrewAI and torch, which measured ~12s on a warm cache. */
export const READINESS_TIMEOUT_MS = Number(
  process.env.READINESS_TIMEOUT_MS ?? 30_000,
);
export const READINESS_INTERVAL_MS = Number(
  process.env.READINESS_INTERVAL_MS ?? 1_000,
);

/**
 * A prep run takes minutes; measured runs have ranged from 123s to 158s.
 * axios defaults to no timeout at all, so this is set explicitly.
 */
export const UPSTREAM_TIMEOUT_MS = Number(
  process.env.UPSTREAM_TIMEOUT_MS ?? 300_000,
);

/**
 * Must outlast UPSTREAM_TIMEOUT_MS so axios always gives up first - otherwise
 * Express drops the client connection mid-run and the caller sees a dead
 * socket instead of a status code.
 */
export const SERVER_REQUEST_TIMEOUT_MS = Number(
  process.env.SERVER_REQUEST_TIMEOUT_MS ?? 360_000,
);

/**
 * The documented name is MONGODB_URI; the existing .env uses MONGODB_URL.
 * Both are accepted so neither has to be renamed.
 */
export const MONGODB_URI = process.env.MONGODB_URI ?? process.env.MONGODB_URL ?? "";

export const HISTORY_PAGE_LIMIT = Number(process.env.HISTORY_PAGE_LIMIT ?? 50);

/**
 * How long a Mongo operation may spend looking for a reachable server.
 *
 * This is the hard bound on what an outage adds to a request. A healthy
 * insert measured 50ms, so 5s is generous for the happy path while capping
 * the worst case at ~3% of a 150s report - rather than the 10s the driver
 * defaults to, which is a long time to keep a caller waiting for a write
 * they never asked about.
 */
export const MONGO_SERVER_SELECTION_TIMEOUT_MS = Number(
  process.env.MONGO_SERVER_SELECTION_TIMEOUT_MS ?? 5_000,
);
