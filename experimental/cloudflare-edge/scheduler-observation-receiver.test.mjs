import assert from "node:assert/strict";
import test from "node:test";
import { createObservationReceiver } from "./scheduler-observation-receiver.mjs";

const clock = () => Date.parse("2026-12-01T15:00:00Z");
const scope = { project: "sample-project", location: "us-central1", job: "refresh-fixture" };
const subscription = "projects/observation-fixture/subscriptions/scheduler-push";
const entry = {
  logName: "projects/sample-project/logs/cloudscheduler.googleapis.com%2Fexecutions",
  insertId: "native-attempt",
  resource: { type: "cloud_scheduler_job", labels: { project_id: scope.project, location: scope.location, job_id: scope.job } },
  timestamp: "2026-12-01T14:59:00Z",
  jsonPayload: {
    "@type": "type.googleapis.com/google.cloud.scheduler.logging.AttemptFinished",
    jobName: "projects/sample-project/locations/us-central1/jobs/refresh-fixture",
    debugInfo: "Original HTTP response code number = 204",
  },
};

function delivery({ authorization = "Bearer signed-fixture", payload, path = "/v1/scheduler-observation" } = {}) {
  const body = payload ?? JSON.stringify({ subscription, message: { data: Buffer.from(JSON.stringify(entry)).toString("base64") } });
  return new Request(`https://receiver.invalid${path}`, {
    method: "POST", headers: { authorization, "content-type": "application/json" }, body,
  });
}

test("checks auth and the exact path and subscription before accessing storage", async () => {
  const receive = createObservationReceiver({ active: true, scope, subscription }, {
    clock, authenticate: async token => token === "Bearer signed-fixture",
    getStore: () => assert.fail("denied deliveries must not access storage"),
  });
  assert.equal((await receive(delivery({ authorization: "" }))).status, 401);
  assert.equal((await receive(delivery({ path: "/unknown" }))).status, 404);
  assert.equal((await receive(delivery({ payload: JSON.stringify({ subscription: "wrong" }) }))).status, 204);
  assert.equal((await receive(delivery({ payload: JSON.stringify({ subscription, message: { data: "!!!!!" } }) }))).status, 204);
  assert.equal((await receive(delivery({ payload: "x".repeat(66_000) }))).status, 413);
});

test("acknowledges only after durable commit and does not rewrite exact replay", async () => {
  let data = null;
  let generation = "0";
  let writes = 0;
  const receive = createObservationReceiver({ active: true, scope, subscription }, {
    clock, authenticate: async () => true,
    getStore: () => ({
      async readForUpdate() { return { data, generation }; },
      async replace(next, expected) {
        assert.equal(expected, generation);
        if (++writes === 1) return false;
        data = next;
        generation = "9";
        return true;
      },
    }),
  });
  assert.equal((await receive(delivery())).status, 204);
  assert.equal(data.attempts.length, 1);
  assert.equal((await receive(delivery())).status, 204);
  assert.equal(writes, 2);
});

test("unconfirmed persistence is retryable and an inactive receiver performs no I/O", async () => {
  const receive = createObservationReceiver({ active: true, scope, subscription }, {
    clock, authenticate: async () => true,
    getStore: () => ({ readForUpdate: async () => { throw new Error("ambiguous storage state"); } }),
  });
  assert.equal((await receive(delivery())).status, 503);
  const inactive = createObservationReceiver({ active: false }, { getStore: () => assert.fail("inactive write") });
  assert.equal((await inactive(delivery())).status, 503);
});
