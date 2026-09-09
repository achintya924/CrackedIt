/**
 * MongoDB connection and the saved-run model.
 *
 * Mongoose rather than the official driver, for two reasons that pull in
 * opposite directions and are resolved differently per field:
 *
 *   - The metadata (company, role, timestamp) genuinely benefits from a
 *     schema: required fields, trimming, defaults and an index for the
 *     history listing, all declared in one place.
 *   - The agent payload does NOT. It has already been validated by Pydantic
 *     upstream, and restating those five models here would duplicate
 *     schemas.py and risk silently dropping fields whenever the Python side
 *     gains one - Mongoose drops unknown paths by default.
 *
 * So metadata is strictly typed and the payload is Mixed: validation where
 * it adds safety, pass-through where a second schema would only add drift.
 */

import mongoose from "mongoose";

import { MONGODB_URI, MONGO_SERVER_SELECTION_TIMEOUT_MS } from "./config.js";

const { Schema } = mongoose;

const runSchema = new Schema(
  {
    company: { type: String, required: true, trim: true, index: true },
    role: { type: String, required: true, trim: true },
    // Explicit rather than relying on _id's embedded timestamp, so it can be
    // indexed and sorted directly.
    createdAt: { type: Date, default: Date.now, index: true },
    durationSeconds: { type: Number },
    result: {
      research: { type: Schema.Types.Mixed, required: true },
      interview_questions: { type: Schema.Types.Mixed, required: true },
      resume_suggestions: { type: Schema.Types.Mixed, required: true },
    },
  },
  { collection: "runs" },
);

export const Run = mongoose.models.Run ?? mongoose.model("Run", runSchema);

/** Fields the history listing returns - deliberately not the payload. */
export const HISTORY_FIELDS = "company role createdAt durationSeconds";

export async function connectToMongo(uri = MONGODB_URI) {
  if (!uri) {
    throw new Error(
      "No MongoDB connection string. Set MONGODB_URI (or MONGODB_URL) in server/.env.",
    );
  }

  // Fail fast rather than buffering commands for 30s behind a dead cluster.
  mongoose.set("bufferCommands", false);

  // Bounds both the initial connect and every later operation: this is the
  // ceiling on what a Mongo outage can add to an in-flight request.
  await mongoose.connect(uri, {
    serverSelectionTimeoutMS: MONGO_SERVER_SELECTION_TIMEOUT_MS,
  });

  return mongoose.connection;
}

export async function disconnectFromMongo() {
  await mongoose.disconnect();
}

export function isConnected() {
  return mongoose.connection.readyState === 1;
}

export default mongoose;
