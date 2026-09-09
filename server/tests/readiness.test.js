/**
 * Readiness probe tests against a stub that becomes ready on a delay.
 *
 * No FastAPI and no pipeline: a throwaway server decides when to start
 * answering, so these cost nothing and finish in seconds.
 */

import assert from "node:assert/strict";
import http from "node:http";
import test from "node:test";

process.env.NODE_ENV = "test";

const { waitForUpstream } = await import("../readiness.js");

/** A server that 503s until `readyAfterMs` has elapsed, then 200s. */
async function stubBecomingReady(readyAfterMs) {
  const startedAt = Date.now();
  let probeCount = 0;

  const server = http.createServer((_req, res) => {
    probeCount += 1;
    const ready = Date.now() - startedAt >= readyAfterMs;
    res.writeHead(ready ? 200 : 503, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ready }));
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    url: `http://127.0.0.1:${server.address().port}/openapi.json`,
    close: () => new Promise((resolve) => server.close(resolve)),
    probes: () => probeCount,
  };
}

/** Bind a port then release it, so it is known-closed rather than guessed. */
async function reserveClosedPort() {
  const probe = http.createServer(() => {});
  await new Promise((resolve) => probe.listen(0, "127.0.0.1", resolve));
  const { port } = probe.address();
  await new Promise((resolve) => probe.close(resolve));
  return port;
}

test("returns ready immediately when upstream is already up", async () => {
  const stub = await stubBecomingReady(0);
  try {
    const result = await waitForUpstream({
      url: stub.url,
      timeoutMs: 5_000,
      intervalMs: 100,
      log: () => {},
    });

    assert.equal(result.ready, true);
    assert.equal(result.attempts, 1);
    assert.ok(result.waitedMs < 1_000, `waited ${result.waitedMs}ms`);
  } finally {
    await stub.close();
  }
});

test("waits for a slow upstream rather than racing ahead", async () => {
  const READY_AFTER = 2_000;
  const stub = await stubBecomingReady(READY_AFTER);
  try {
    const result = await waitForUpstream({
      url: stub.url,
      timeoutMs: 10_000,
      intervalMs: 200,
      log: () => {},
    });

    assert.equal(result.ready, true);
    // The point of the test: it did not report ready before the stub was.
    assert.ok(
      result.waitedMs >= READY_AFTER,
      `reported ready after ${result.waitedMs}ms, before upstream was ready at ${READY_AFTER}ms`,
    );
    assert.ok(result.attempts > 1, "should have polled more than once");
    assert.ok(stub.probes() > 1, "stub should have seen repeated probes");
  } finally {
    await stub.close();
  }
});

test("polls repeatedly instead of giving up on the first failure", async () => {
  const stub = await stubBecomingReady(1_500);
  try {
    const result = await waitForUpstream({
      url: stub.url,
      timeoutMs: 10_000,
      intervalMs: 250,
      log: () => {},
    });

    assert.equal(result.ready, true);
    assert.ok(result.attempts >= 5, `only ${result.attempts} attempts`);
  } finally {
    await stub.close();
  }
});

test("gives up after the timeout when upstream never becomes ready", async () => {
  const stub = await stubBecomingReady(60_000); // far beyond the probe window
  try {
    const result = await waitForUpstream({
      url: stub.url,
      timeoutMs: 1_500,
      intervalMs: 250,
      log: () => {},
    });

    assert.equal(result.ready, false);
    assert.ok(result.waitedMs >= 1_500);
    assert.equal(result.lastError, "HTTP 503");
  } finally {
    await stub.close();
  }
});

test("reports a connection refusal rather than throwing", async () => {
  const deadPort = await reserveClosedPort();

  const result = await waitForUpstream({
    url: `http://127.0.0.1:${deadPort}/openapi.json`,
    timeoutMs: 1_200,
    intervalMs: 300,
    log: () => {},
  });

  assert.equal(result.ready, false);
  assert.match(String(result.lastError), /ECONNREFUSED/);
});

test("logs what it is waiting for", async () => {
  const stub = await stubBecomingReady(0);
  const lines = [];
  try {
    await waitForUpstream({
      url: stub.url,
      timeoutMs: 3_000,
      intervalMs: 100,
      log: (line) => lines.push(line),
    });

    assert.ok(lines.some((l) => l.includes("waiting for FastAPI")));
    assert.ok(lines.some((l) => l.includes("ready after")));
  } finally {
    await stub.close();
  }
});
