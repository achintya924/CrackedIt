/**
 * Storage and retrieval tests for saved runs.
 *
 * These run against an in-memory MongoDB rather than Atlas: the logic under
 * test is the schema, the save path and the two history endpoints, none of
 * which care which server they talk to. It also means the suite needs no
 * credentials and leaves no rows behind in a real cluster.
 *
 * No pipeline runs here either - the saved run is a fixture, since Phase 8a
 * already proved a real report reaches the gateway intact.
 */

import assert from "node:assert/strict";
import test, { after, before } from "node:test";

process.env.NODE_ENV = "test";

const { MongoMemoryServer } = await import("mongodb-memory-server");
const mongoose = (await import("mongoose")).default;
const { Run, HISTORY_FIELDS } = await import("../db.js");
const { app } = await import("../index.js");

let mongod;
let server;
let baseUrl;

/** A saved run shaped like a real FastAPI response. */
function fixture(overrides = {}) {
  return {
    company: "Zoho",
    role: "Backend Engineer - Database and Query Performance",
    durationSeconds: 157.6,
    result: {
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
        questions: [{ question: "How would you index this?", rationale: "Tests SQL depth." }],
      },
      resume_suggestions: {
        company: "Zoho",
        role: "Backend Engineer",
        bullets: [
          {
            bullet:
              "Engineered the data layer of a FastAPI analytics platform handling 270,000+ records.",
            rationale: "Matches their query-performance focus.",
          },
        ],
        gaps: [],
      },
    },
    ...overrides,
  };
}

async function get(path) {
  const response = await fetch(`${baseUrl}${path}`);
  return { status: response.status, body: await response.json() };
}

before(async () => {
  mongod = await MongoMemoryServer.create();
  mongoose.set("bufferCommands", false);
  await mongoose.connect(mongod.getUri(), { dbName: "crackedit_test" });

  server = app.listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  baseUrl = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
  await mongoose.disconnect();
  await mongod.stop();
});

test("saves a run and returns it with an id", async () => {
  await Run.deleteMany({});
  const saved = await Run.create(fixture());

  assert.ok(saved._id);
  assert.equal(saved.company, "Zoho");
  assert.ok(saved.createdAt instanceof Date, "createdAt should default to now");
});

test("stores the full agent payload without dropping fields", async () => {
  await Run.deleteMany({});
  const saved = await Run.create(fixture());
  const reloaded = await Run.findById(saved._id).lean();

  // Mixed is used precisely so nested agent output survives round-tripping.
  assert.deepEqual(reloaded.result.research, fixture().result.research);
  assert.deepEqual(
    reloaded.result.resume_suggestions.bullets[0].bullet,
    fixture().result.resume_suggestions.bullets[0].bullet,
  );
  assert.deepEqual(reloaded.result.interview_questions.questions, [
    { question: "How would you index this?", rationale: "Tests SQL depth." },
  ]);
});

test("rejects a run missing required metadata", async () => {
  await assert.rejects(
    () => Run.create({ role: "Backend Engineer", result: fixture().result }),
    /company/,
  );
});

test("GET /api/history lists runs, newest first", async () => {
  await Run.deleteMany({});
  await Run.create(fixture({ company: "Infosys", createdAt: new Date("2026-01-01") }));
  await Run.create(fixture({ company: "TCS", createdAt: new Date("2026-06-01") }));
  await Run.create(fixture({ company: "Zoho", createdAt: new Date("2026-09-01") }));

  const { status, body } = await get("/api/history");

  assert.equal(status, 200);
  assert.equal(body.count, 3);
  assert.deepEqual(
    body.runs.map((r) => r.company),
    ["Zoho", "TCS", "Infosys"],
  );
});

test("GET /api/history omits the heavy payload", async () => {
  await Run.deleteMany({});
  await Run.create(fixture());

  const { body } = await get("/api/history");
  const [entry] = body.runs;

  assert.deepEqual(Object.keys(entry).sort(), [
    "company",
    "createdAt",
    "durationSeconds",
    "id",
    "role",
  ]);
  assert.equal(entry.research, undefined);
  assert.equal(entry.result, undefined);
  assert.ok(!HISTORY_FIELDS.includes("result"), "projection must not select result");
});

test("GET /api/history/:id returns the full result", async () => {
  await Run.deleteMany({});
  const saved = await Run.create(fixture());

  const { status, body } = await get(`/api/history/${saved._id}`);

  assert.equal(status, 200);
  assert.equal(body.id, saved._id.toString());
  assert.equal(body.company, "Zoho");
  assert.equal(body.research.company, "Zoho");
  assert.equal(body.interview_questions.questions.length, 1);
  assert.match(body.resume_suggestions.bullets[0].bullet, /270,000\+ records/);
  assert.deepEqual(body.resume_suggestions.gaps, []);
});

test("GET /api/history/:id returns 404 for a missing run", async () => {
  const absent = new mongoose.Types.ObjectId();

  const { status, body } = await get(`/api/history/${absent}`);

  assert.equal(status, 404);
  assert.match(body.detail, /No run found/);
});

test("GET /api/history/:id returns 400 for a malformed id, not 500", async () => {
  const { status, body } = await get("/api/history/not-an-object-id");

  assert.equal(status, 400);
  assert.match(body.detail, /Not a valid run id/);
});

test("an empty history lists cleanly rather than erroring", async () => {
  await Run.deleteMany({});

  const { status, body } = await get("/api/history");

  assert.equal(status, 200);
  assert.equal(body.count, 0);
  assert.deepEqual(body.runs, []);
});
