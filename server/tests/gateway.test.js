/**
 * Gateway pass-through tests against a stubbed FastAPI.
 *
 * No real pipeline runs here: a throwaway HTTP server stands in for FastAPI
 * and returns canned responses, so these cost nothing and finish instantly.
 */

import assert from "node:assert/strict";
import http from "node:http";
import test, { after, before } from "node:test";

process.env.NODE_ENV = "test";

let stub;
let stubPort;
let gateway;
let gatewayPort;

/** Whatever the stub should answer with next. */
let nextResponse = { status: 200, body: { ok: true }, headers: {} };
/** What the stub actually received, so forwarding can be asserted. */
let lastRequest = null;

before(async () => {
  stub = http.createServer((req, res) => {
    let raw = "";
    req.on("data", (chunk) => (raw += chunk));
    req.on("end", () => {
      lastRequest = { url: req.url, method: req.method, body: JSON.parse(raw || "{}") };
      res.writeHead(nextResponse.status, {
        "Content-Type": "application/json",
        ...nextResponse.headers,
      });
      res.end(JSON.stringify(nextResponse.body));
    });
  });
  await new Promise((resolve) => stub.listen(0, "127.0.0.1", resolve));
  stubPort = stub.address().port;

  process.env.FASTAPI_URL = `http://127.0.0.1:${stubPort}/prep-report`;
  const { app } = await import("../index.js");
  gateway = app.listen(0, "127.0.0.1");
  await new Promise((resolve) => gateway.once("listening", resolve));
  gatewayPort = gateway.address().port;
});

after(async () => {
  await new Promise((resolve) => gateway.close(resolve));
  await new Promise((resolve) => stub.close(resolve));
});

async function callGateway(body) {
  const response = await fetch(
    `http://127.0.0.1:${gatewayPort}/api/prep-report`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
  return { status: response.status, headers: response.headers, body: await response.json() };
}

test("forwards the request body to FastAPI unchanged", async () => {
  nextResponse = { status: 200, body: { company: "Zoho" }, headers: {} };

  await callGateway({ company: "Zoho", role: "Backend Engineer" });

  assert.equal(lastRequest.method, "POST");
  assert.equal(lastRequest.url, "/prep-report");
  assert.deepEqual(lastRequest.body, { company: "Zoho", role: "Backend Engineer" });
});

test("returns a 200 body unchanged", async () => {
  const payload = {
    company: "Zoho",
    role: "Backend Engineer",
    research: { company: "Zoho", what_they_do: ["Builds SaaS."] },
    interview_questions: { questions: [{ question: "q", rationale: "r" }] },
    resume_suggestions: { bullets: [{ bullet: "b", rationale: "r" }], gaps: [] },
  };
  nextResponse = { status: 200, body: payload, headers: {} };

  const result = await callGateway({ company: "Zoho", role: "Backend Engineer" });

  assert.equal(result.status, 200);
  assert.deepEqual(result.body, payload);
});

test("passes a 429 through as 429, not a generic 500", async () => {
  nextResponse = {
    status: 429,
    body: { detail: "Another request is already processing, please retry shortly." },
    headers: {},
  };

  const result = await callGateway({ company: "Zoho", role: "Backend Engineer" });

  assert.equal(result.status, 429);
  assert.match(result.body.detail, /already processing/);
});

test("passes the Retry-After header through on a rate limit", async () => {
  nextResponse = {
    status: 429,
    body: { detail: "Upstream provider rate limit hit during crew." },
    headers: { "Retry-After": "42" },
  };

  const result = await callGateway({ company: "Zoho", role: "Backend Engineer" });

  assert.equal(result.status, 429);
  assert.equal(result.headers.get("retry-after"), "42");
});

test("passes a 422 validation error through", async () => {
  nextResponse = {
    status: 422,
    body: { detail: [{ loc: ["body", "company"], msg: "String should have at least 1 character" }] },
    headers: {},
  };

  const result = await callGateway({ company: "", role: "Backend Engineer" });

  assert.equal(result.status, 422);
  assert.ok(Array.isArray(result.body.detail));
});

test("passes a 502 pipeline failure through", async () => {
  nextResponse = {
    status: 502,
    body: { detail: "Prep pipeline failed during crew." },
    headers: {},
  };

  const result = await callGateway({ company: "Zoho", role: "Backend Engineer" });

  assert.equal(result.status, 502);
  assert.match(result.body.detail, /failed during crew/);
});

test("passes a 500 misconfiguration through", async () => {
  nextResponse = { status: 500, body: { detail: "Server is misconfigured." }, headers: {} };

  const result = await callGateway({ company: "Zoho", role: "Backend Engineer" });

  assert.equal(result.status, 500);
});

/** Bind a port then release it, so it is known-closed rather than guessed. */
async function reserveClosedPort() {
  const probe = http.createServer(() => {});
  await new Promise((resolve) => probe.listen(0, "127.0.0.1", resolve));
  const { port } = probe.address();
  await new Promise((resolve) => probe.close(resolve));
  return port;
}

test("reports 502 when FastAPI is unreachable", async () => {
  // Guessing stubPort + 1 was flaky: that port can belong to something else,
  // which answers 404 instead of refusing the connection.
  const deadPort = await reserveClosedPort();
  const previous = process.env.FASTAPI_URL;
  process.env.FASTAPI_URL = `http://127.0.0.1:${deadPort}/prep-report`;

  const { app: freshApp } = await import(`../index.js?dead=${Date.now()}`);
  const freshServer = freshApp.listen(0, "127.0.0.1");
  await new Promise((resolve) => freshServer.once("listening", resolve));

  const response = await fetch(
    `http://127.0.0.1:${freshServer.address().port}/api/prep-report`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company: "Zoho", role: "Backend Engineer" }),
    },
  );
  const body = await response.json();

  await new Promise((resolve) => freshServer.close(resolve));
  process.env.FASTAPI_URL = previous;

  assert.equal(response.status, 502);
  assert.match(body.detail, /Is it running\?/);
});

test("times out with 504 rather than hanging forever", async () => {
  const slow = http.createServer(() => {
    // Never responds, so the gateway's own timeout has to fire.
  });
  await new Promise((resolve) => slow.listen(0, "127.0.0.1", resolve));

  const previous = process.env.FASTAPI_URL;
  process.env.FASTAPI_URL = `http://127.0.0.1:${slow.address().port}/prep-report`;
  process.env.UPSTREAM_TIMEOUT_MS = "1000";

  const { app: freshApp } = await import(`../index.js?slow=${Date.now()}`);
  const freshServer = freshApp.listen(0, "127.0.0.1");
  await new Promise((resolve) => freshServer.once("listening", resolve));

  const response = await fetch(
    `http://127.0.0.1:${freshServer.address().port}/api/prep-report`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company: "Zoho", role: "Backend Engineer" }),
    },
  );
  const body = await response.json();

  await new Promise((resolve) => freshServer.close(resolve));
  await new Promise((resolve) => slow.close(resolve));
  process.env.FASTAPI_URL = previous;
  delete process.env.UPSTREAM_TIMEOUT_MS;

  assert.equal(response.status, 504);
  assert.match(body.detail, /did not respond within/);
});
