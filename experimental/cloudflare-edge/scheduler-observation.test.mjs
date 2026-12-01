import assert from "node:assert/strict";
import test from "node:test";

import {
  mergeObservation,
  projectAttempt,
  readSchedulerObservation,
} from "./scheduler-observation.mjs";

const scope = {
  project: "sample-project",
  location: "us-central1",
  job: "refresh-fixture",
};
const now = Date.parse("2026-12-01T15:00:00Z");
const minute = 60_000;
const type = "type.googleapis.com/google.cloud.scheduler.logging.AttemptFinished";
const logName = "projects/sample-project/logs/cloudscheduler.googleapis.com%2Fexecutions";
const jobName = "projects/sample-project/locations/us-central1/jobs/refresh-fixture";

function nativeEvent(id, offset = -minute, code = 204) {
  return {
    logName,
    insertId: id,
    resource: {
      type: "cloud_scheduler_job",
      labels: { project_id: scope.project, location: scope.location, job_id: scope.job },
    },
    timestamp: new Date(now + offset).toISOString(),
    jsonPayload: {
      "@type": type,
      jobName,
      debugInfo: `URL_CRAWLED. Original HTTP response code number = ${code}`,
      url: "https://example.invalid/private?discard=this",
    },
  };
}

function accept(state, event, at = now) {
  return mergeObservation(state, projectAttempt(event, scope, at), scope, at);
}

test("projects a native attempt without retaining raw log identifiers or target URL", () => {
  const event = nativeEvent("raw-insert-id");
  const state = accept(null, event);
  assert.deepEqual(readSchedulerObservation(state, scope, now), {
    ok: false,
    last_observed: { finished_at: event.timestamp, http_status: 204 },
  });
  assert.doesNotMatch(JSON.stringify(state), /raw-insert-id|example\.invalid|debugInfo/);
});

test("rejects every wrong native scope component", () => {
  const changes = [
    event => { event.logName = "projects/sample-project/logs/other"; },
    event => { event.resource.type = "global"; },
    event => { event.resource.labels.project_id = "other-project"; },
    event => { event.resource.labels.location = "us-west1"; },
    event => { event.resource.labels.job_id = "other-job"; },
    event => { event.jsonPayload.jobName = jobName + "-other"; },
    event => { event.jsonPayload["@type"] = type + "Other"; },
  ];
  for (const change of changes) {
    const event = nativeEvent("scope");
    change(event);
    assert.throws(() => projectAttempt(event, scope, now), /scope/);
  }
});

test("validates native UTC timestamps and never uses a delivery time to restore freshness", () => {
  for (const timestamp of ["2026-11-31T15:00:00Z", "2026-12-01T15:00:00.000000001Z", "2026-12-01T14:59:00+00:00"]) {
    const event = { ...nativeEvent("time"), timestamp };
    assert.throws(() => projectAttempt(event, scope, now), /time/);
  }
  assert.throws(() => projectAttempt(nativeEvent("future", 1), scope, now), /time/);
  const old = nativeEvent("late", -60 * minute - 1);
  assert.deepEqual(readSchedulerObservation(accept(null, old), scope, now), { ok: false });
  const cutoff = nativeEvent("cutoff", -60 * minute);
  assert.deepEqual(readSchedulerObservation(accept(null, cutoff), scope, now), {
    ok: false,
    last_observed: { finished_at: cutoff.timestamp, http_status: 204 },
  });
});

test("an unavailable or ambiguous native response keeps the affected history unknown", () => {
  for (const debugInfo of [undefined, "Original HTTP response code number = 204; Original HTTP response code number = 503"]) {
    const event = nativeEvent("ambiguous");
    event.jsonPayload.debugInfo = debugInfo;
    const state = accept(accept(null, nativeEvent("valid")), event);
    assert.deepEqual(readSchedulerObservation(state, scope, now), { ok: false });
  }
});

test("deduplicates equivalent native events and retains conflicting duplicates as unknown", () => {
  const original = nativeEvent("duplicate");
  const state = accept(null, original);
  assert.equal(accept(state, { ...original, receiveTimestamp: new Date(now).toISOString() }), state);
  const conflicting = accept(state, nativeEvent("duplicate", -minute, 503));
  assert.deepEqual(readSchedulerObservation(conflicting, scope, now), { ok: false });
  assert.deepEqual(readSchedulerObservation(accept(conflicting, nativeEvent("newer", -500)), scope, now), { ok: false });
});

test("uses native submillisecond precision for deduplication and ordering", () => {
  const first = { ...nativeEvent("shared", -minute, 204), timestamp: "2026-12-01T14:59:00.001000001Z" };
  const later = { ...nativeEvent("shared", -minute, 503), timestamp: "2026-12-01T14:59:00.00100001Z" };
  const laterCanonical = { ...later, timestamp: "2026-12-01T14:59:00.001000010Z" };
  const state = accept(accept(null, later), first);
  assert.equal(state.attempts.length, 2);
  assert.notEqual(state.attempts[0].id, state.attempts[1].id);
  assert.equal(state.incomplete_through, null);
  assert.equal(accept(state, laterCanonical), state);
  assert.deepEqual(readSchedulerObservation(state, scope, now), {
    ok: false,
    last_observed: { finished_at: laterCanonical.timestamp, http_status: 503 },
  });
});

test("orders delayed observations by native completion time", () => {
  const newer = nativeEvent("latest", -500);
  const older = nativeEvent("out-of-order", -minute, 503);
  const state = accept(accept(null, newer), older);
  assert.deepEqual(readSchedulerObservation(state, scope, now), {
    ok: false,
    last_observed: { finished_at: newer.timestamp, http_status: 204 },
  });
  assert.deepEqual(state.attempts.map(attempt => attempt.finished_at), [newer.timestamp, older.timestamp]);
});

test("rejects the twentieth in-window attempt and keeps retained state bounded", () => {
  let state = null;
  for (let count = 0; count < 90; count++) {
    state = accept(state, nativeEvent(`attempt-${count}`, -count - 1));
    if (count === 18) assert.equal(readSchedulerObservation(state, scope, now).last_observed.http_status, 204);
    if (count >= 19) assert.deepEqual(readSchedulerObservation(state, scope, now), { ok: false });
  }
  assert.ok(state.attempts.length <= 64);
  assert.ok(Buffer.byteLength(JSON.stringify(state)) < 8_192);
});

test("missing, wrong-scope, malformed, oversized or stale storage cannot assert health", () => {
  const state = accept(null, nativeEvent("good"));
  for (const invalid of [null, { ...state, extra: "x" }, { ...state, scope: { ...scope, job: "other" } },
    { ...state, attempts: [{ ...state.attempts[0], http_status: 0 }] }]) {
    assert.deepEqual(readSchedulerObservation(invalid, scope, now), { ok: false });
  }
  assert.deepEqual(readSchedulerObservation(state, scope, now + 60 * minute), { ok: false });
});
