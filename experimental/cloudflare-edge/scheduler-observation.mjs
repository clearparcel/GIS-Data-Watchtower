import { createHash } from "node:crypto";

const ATTEMPT_TYPE = "type.googleapis.com/google.cloud.scheduler.logging.AttemptFinished";
const WINDOW_MS = 60 * 60 * 1000;
const RETENTION_MS = 2 * WINDOW_MS;
const RETAINED_ATTEMPTS = 64;
const QUERY_LIMIT = 20;
const ID_PATTERN = /^[A-Za-z0-9_-]{43}$/;
const UTC_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.(\d{1,9}))?Z$/;
const HTTP_CODE = /Original HTTP response code number = ([1-5][0-9]{2})(?![0-9])/g;

function exactFields(value, fields) {
  return value !== null && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));
}

export function validateSchedulerScope(scope) {
  if (typeof scope?.project !== "string" || !/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(scope.project) ||
      typeof scope.location !== "string" || !/^[a-z][a-z0-9-]{1,39}$/.test(scope.location) ||
      typeof scope.job !== "string" || !/^[A-Za-z0-9_-]{1,128}$/.test(scope.job)) {
    throw new Error("invalid scheduler scope");
  }
  return { project: scope.project, location: scope.location, job: scope.job };
}

function validClock(now) {
  return Number.isSafeInteger(now) && now >= RETENTION_MS && now <= 8_640_000_000_000_000;
}

function parseTimestamp(timestamp, now) {
  const fraction = typeof timestamp === "string" ? UTC_TIMESTAMP.exec(timestamp) : null;
  if (!fraction || !validClock(now)) throw new Error("invalid observation time");
  const finished = Date.parse(timestamp);
  if (!Number.isFinite(finished) || !validClock(finished) || finished > now ||
      new Date(finished).toISOString().slice(0, 19) !== timestamp.slice(0, 19) ||
      (finished === now && /[1-9]/.test(fraction[1]?.slice(3) ?? ""))) {
    throw new Error("invalid observation time");
  }
  return finished;
}

function preciseTimestamp(timestamp) {
  const seconds = timestamp.slice(0, 19);
  const fraction = timestamp[19] === "." ? timestamp.slice(20, -1) : "";
  return seconds + "." + fraction.padEnd(9, "0") + "Z";
}

function canonicalTimestamp(timestamp) {
  const precise = preciseTimestamp(timestamp);
  return precise.endsWith("000000Z") ? precise.slice(0, 23) + "Z" : precise;
}

export function projectAttempt(entry, inputScope, now) {
  const { project, location, job } = validateSchedulerScope(inputScope);
  const expectedLog = `projects/${project}/logs/cloudscheduler.googleapis.com%2Fexecutions`;
  const resource = entry?.resource;
  const labels = resource?.labels;
  const payload = entry?.jsonPayload;
  if (entry?.logName !== expectedLog || resource?.type !== "cloud_scheduler_job" ||
      labels?.project_id !== project || labels?.location !== location || labels?.job_id !== job ||
      payload?.["@type"] !== ATTEMPT_TYPE ||
      payload?.jobName !== `projects/${project}/locations/${location}/jobs/${job}`) {
    throw new Error("scheduler event scope mismatch");
  }
  if (typeof entry.insertId !== "string" || !/^[\x21-\x7e]{1,128}$/.test(entry.insertId)) {
    throw new Error("invalid scheduler event identity");
  }
  parseTimestamp(entry.timestamp, now);
  const matches = typeof payload.debugInfo === "string" && payload.debugInfo.length <= 4096
    ? Array.from(payload.debugInfo.matchAll(HTTP_CODE)) : [];
  const id = createHash("sha256").update(expectedLog).update("\0").update(entry.insertId)
    .update("\0").update(preciseTimestamp(entry.timestamp)).digest("base64url");
  return { id, finished_at: canonicalTimestamp(entry.timestamp), http_status: matches.length === 1 ? Number(matches[0][1]) : null };
}

function attemptTime(attempt, now) {
  if (!exactFields(attempt, ["id", "finished_at", "http_status"]) ||
      typeof attempt.id !== "string" || !ID_PATTERN.test(attempt.id) ||
      (attempt.http_status !== null && (!Number.isInteger(attempt.http_status) ||
        attempt.http_status < 100 || attempt.http_status > 599))) {
    throw new Error("malformed scheduler observation");
  }
  const finished = parseTimestamp(attempt.finished_at, now);
  if (canonicalTimestamp(attempt.finished_at) !== attempt.finished_at) throw new Error("noncanonical observation time");
  return finished;
}

function orderAttempts(left, right) {
  const leftTime = preciseTimestamp(left.finished_at);
  const rightTime = preciseTimestamp(right.finished_at);
  if (rightTime !== leftTime) return rightTime < leftTime ? -1 : 1;
  return left.id < right.id ? -1 : Number(left.id !== right.id);
}

function validateState(state, scope, now) {
  if (!exactFields(state, ["version", "scope", "attempts", "incomplete_through"]) || state.version !== 1 ||
      !exactFields(state.scope, ["project", "location", "job"]) || state.scope.project !== scope.project ||
      state.scope.location !== scope.location || state.scope.job !== scope.job ||
      !validClock(now) || !Array.isArray(state.attempts) || state.attempts.length > RETAINED_ATTEMPTS ||
      (state.incomplete_through !== null && (!validClock(state.incomplete_through) || state.incomplete_through > now))) {
    throw new Error("invalid observation state");
  }
  const ids = new Set();
  for (const [index, attempt] of state.attempts.entries()) {
    attemptTime(attempt, now);
    if (ids.has(attempt.id) || (index > 0 && orderAttempts(state.attempts[index - 1], attempt) >= 0)) {
      throw new Error("invalid observation order or duplicate");
    }
    ids.add(attempt.id);
  }
}

export function mergeObservation(current, attempt, inputScope, now) {
  const scope = validateSchedulerScope(inputScope);
  const finished = attemptTime(attempt, now);
  const state = current ?? { version: 1, scope, attempts: [], incomplete_through: null };
  validateState(state, scope, now);

  const cutoff = now - RETENTION_MS;
  if (finished < cutoff) return current;
  const previous = state.attempts.find(record => record.id === attempt.id);
  if (previous?.finished_at === attempt.finished_at && previous.http_status === attempt.http_status) return current;

  let incompleteThrough = state.incomplete_through ?? 0;
  const attempts = state.attempts.filter(record => Date.parse(record.finished_at) >= cutoff);
  if (previous) {
    incompleteThrough = Math.max(incompleteThrough, finished, Date.parse(previous.finished_at));
    if (incompleteThrough === state.incomplete_through && attempts.length === state.attempts.length) return current;
  } else {
    attempts.push(attempt);
    attempts.sort(orderAttempts);
    if (attempts.length > RETAINED_ATTEMPTS) {
      incompleteThrough = Math.max(incompleteThrough, Date.parse(attempts.pop().finished_at));
    }
  }
  return { version: 1, scope, attempts, incomplete_through: incompleteThrough >= cutoff ? incompleteThrough : null };
}

export function readSchedulerObservation(state, inputScope, now) {
  try {
    const scope = validateSchedulerScope(inputScope);
    validateState(state, scope, now);
    const cutoff = now - WINDOW_MS;
    const recent = state.attempts.filter(attempt => Date.parse(attempt.finished_at) >= cutoff);
    if ((state.incomplete_through !== null && state.incomplete_through >= cutoff) ||
        recent.length === 0 || recent.length >= QUERY_LIMIT || recent.some(attempt => attempt.http_status === null)) {
      return { ok: false };
    }
    // Delivered completions do not establish coverage of scheduled runs. Keep the last
    // observed completion available for diagnosis without offering it as window health.
    const { finished_at, http_status } = recent[0];
    return { ok: false, last_observed: { finished_at, http_status } };
  } catch {
    return { ok: false };
  }
}
