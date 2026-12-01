import http from "node:http";
import { Readable } from "node:stream";
import { pathToFileURL } from "node:url";
import { boundedJson } from "./report-auth.mjs";
import { verifySchedulerPushToken } from "./scheduler-observation-auth.mjs";
import { mergeObservation, projectAttempt, validateSchedulerScope } from "./scheduler-observation.mjs";
import { makeObservationStore, validateObservationLocation } from "./scheduler-observation-store.mjs";

const ROUTE = "/v1/scheduler-observation";
const MAX_ENVELOPE_BYTES = 65_536;
const MAX_ENTRY_BYTES = 32_768;
const RECEIVE_MS = 12_000;
const TOKEN_ENDPOINT = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token";

class RequestLimit extends Error {}

async function readEnvelope(request, timeout) {
  const length = request.headers.get("content-length");
  if ((length !== null && (!/^\d{1,6}$/.test(length) || Number(length) > MAX_ENVELOPE_BYTES))) throw new RequestLimit();
  if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get("content-type") ?? "") ||
      request.headers.has("content-encoding") || !request.body) throw new Error("invalid envelope");
  const reader = request.body.getReader();
  let timer;
  const read = async () => {
    const chunks = [];
    let count = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      count += value.byteLength;
      if (count > MAX_ENVELOPE_BYTES) throw new RequestLimit();
      chunks.push(value);
    }
    if (length !== null && count !== Number(length)) throw new Error("invalid framing");
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks, count)));
  };
  try {
    return await Promise.race([read(), new Promise((_, reject) => { timer = setTimeout(() => reject(new RequestLimit()), timeout); })]);
  } finally {
    clearTimeout(timer);
    reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function decodeLogEntry(envelope, subscription) {
  const data = envelope?.message?.data;
  if (envelope?.subscription !== subscription || typeof data !== "string" || data.length < 4 ||
      data.length > Math.ceil(MAX_ENTRY_BYTES / 3) * 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(data)) {
    throw new Error("unexpected delivery");
  }
  const bytes = Buffer.from(data, "base64");
  if (bytes.length > MAX_ENTRY_BYTES || bytes.toString("base64") !== data) throw new Error("invalid delivery encoding");
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
}

export function createObservationReceiver(config, { authenticate, getStore, clock = Date.now, record = () => {} } = {}) {
  if (typeof config?.active !== "boolean") throw new Error("explicit receiver state required");
  const scope = config.active ? validateSchedulerScope(config.scope) : null;
  if (config.active && (!/^projects\/[a-z][a-z0-9-]{4,28}[a-z0-9]\/subscriptions\/[A-Za-z][A-Za-z0-9_-]{2,127}$/.test(config.subscription ?? "") ||
      typeof authenticate !== "function" || typeof getStore !== "function")) throw new Error("invalid receiver configuration");
  return async request => {
    const url = new URL(request.url);
    if (request.method !== "POST" || url.pathname !== ROUTE || url.search) return new Response(null, { status: 404 });
    if (!scope) return new Response(null, { status: 503 });
    const deadline = clock() + RECEIVE_MS;
    if (request.headers.has("x-serverless-authorization") || !await authenticate(request.headers.get("authorization"))) {
      return new Response(null, { status: 401 });
    }
    let attempt;
    try {
      const envelope = await readEnvelope(request, Math.min(3_000, Math.max(1, deadline - clock())));
      attempt = projectAttempt(decodeLogEntry(envelope, config.subscription), scope, clock());
    } catch (error) {
      record(error instanceof RequestLimit ? "delivery_limit" : "delivery_rejected");
      return new Response(null, { status: error instanceof RequestLimit ? 413 : 204 });
    }
    try {
      const store = await getStore(deadline);
      for (let retry = 0; retry < 2 && clock() < deadline; retry++) {
        const { data, generation } = await store.readForUpdate();
        const next = mergeObservation(data, attempt, scope, clock());
        if (next === data || await store.replace(next, generation)) {
          record(next === data ? "delivery_unchanged" : "delivery_committed");
          return new Response(null, { status: 204 });
        }
      }
    } catch {
      // A failed or ambiguous write is retryable. Native identity makes a subsequent delivery idempotent.
    }
    record("delivery_retryable");
    return new Response(null, { status: 503 });
  };
}

export function receiverConfig(env) {
  if (env.OBSERVATION_ACTIVE === undefined || env.OBSERVATION_ACTIVE === "false") return { active: false };
  if (env.OBSERVATION_ACTIVE !== "true" || env.OBSERVATION_ENV !== "staging") throw new Error("isolated receiver required");
  const identity = { audience: env.OBSERVATION_AUDIENCE, subject: env.OBSERVATION_PUSH_SUB, email: env.OBSERVATION_PUSH_EMAIL };
  if (!/^https:\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)*\.run\.app$/.test(identity.audience ?? "") ||
      !/^[0-9]{10,32}$/.test(identity.subject ?? "") ||
      !/^[a-z][a-z0-9-]{4,29}@[a-z][a-z0-9-]{4,28}[a-z0-9]\.iam\.gserviceaccount\.com$/.test(identity.email ?? "")) {
    throw new Error("invalid push identity");
  }
  return {
    active: true, identity, subscription: env.OBSERVATION_SUBSCRIPTION,
    scope: validateSchedulerScope({ project: env.OBSERVATION_PROJECT, location: env.OBSERVATION_LOCATION, job: env.OBSERVATION_JOB }),
    storage: validateObservationLocation({ bucket: env.OBSERVATION_BUCKET, object: env.OBSERVATION_OBJECT }),
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const config = receiverConfig(process.env);
  const receive = createObservationReceiver(config, {
    authenticate: authorization => verifySchedulerPushToken(authorization, config.identity),
    async getStore(deadline) {
      const remaining = deadline - Date.now();
      if (remaining < 1) throw new Error("receiver deadline");
      const result = await boundedJson(TOKEN_ENDPOINT, { method: "GET", headers: { "Metadata-Flavor": "Google" } }, {
        ms: Math.min(3_500, remaining), max: 16_384,
      });
      if (result.status !== 200 || result.data?.token_type?.toLowerCase() !== "bearer" ||
          !Number.isFinite(result.data.expires_in) || result.data.expires_in < 60) throw new Error("metadata unavailable");
      return makeObservationStore(config.storage, result.data.access_token, { ms: deadline - Date.now() });
    },
    record: event => console.log(JSON.stringify({ event })),
  });
  http.createServer({ headersTimeout: 5_000, requestTimeout: 15_000, maxHeaderSize: 16_384 }, async (req, res) => {
    try {
      const headers = new Headers(req.headers);
      const input = `https://receiver.invalid${req.url}`;
      const body = req.method === "POST" ? Readable.toWeb(req) : undefined;
      const response = await receive(new Request(input, { method: req.method, headers, body, duplex: "half" }));
      res.writeHead(response.status, { "Cache-Control": "no-store", Connection: "close" }).end();
    } catch {
      res.writeHead(400, { "Cache-Control": "no-store", Connection: "close" }).end();
    }
  }).listen(Number(process.env.PORT ?? 8080), "0.0.0.0");
}
