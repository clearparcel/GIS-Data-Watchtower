import assert from "node:assert/strict";
import test from "node:test";
import { makeObservationStore } from "./scheduler-observation-store.mjs";

const bucket = "synthetic-observations";
const object = "scheduler/observations-v1.json";
const data = { synthetic: true };
const response = (status, body) => new Response(body === undefined ? null : JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" },
});

test("reads only the exact observation object from the pinned Storage endpoint", async () => {
  const store = makeObservationStore({ bucket, object }, "fixture-token", {
    fetcher(url, options) {
      assert.equal(url, "https://storage.googleapis.com/storage/v1/b/synthetic-observations/o/scheduler%2Fobservations-v1.json?alt=media");
      assert.equal(options.method, "GET");
      assert.equal(options.redirect, "manual");
      assert.equal(options.headers.Authorization, "Bearer fixture-token");
      return response(200, data);
    },
  });
  assert.deepEqual(await store.read(), data);
});

test("reads content at the same generation used for replacement and distinguishes the CAS conflict", async () => {
  let step = 0;
  const store = makeObservationStore({ bucket, object }, "fixture-token", {
    fetcher(rawUrl, options) {
      const url = new URL(rawUrl);
      switch (step++) {
        case 0:
          assert.equal(url.search, "?fields=generation");
          return response(200, { generation: "9175773860448117" });
        case 1:
          assert.equal(url.searchParams.get("generation"), "9175773860448117");
          assert.equal(url.searchParams.get("alt"), "media");
          return response(200, data);
        default:
          assert.equal(url.pathname, "/upload/storage/v1/b/synthetic-observations/o");
          assert.equal(url.searchParams.get("ifGenerationMatch"), "9175773860448117");
          assert.equal(url.searchParams.get("name"), object);
          assert.equal(options.method, "POST");
          assert.deepEqual(JSON.parse(options.body), data);
          return response(412);
      }
    },
  });
  const current = await store.readForUpdate();
  assert.deepEqual(current, { data, generation: "9175773860448117" });
  assert.equal(await store.replace(data, current.generation), false);
});

test("requires zero generation to create an absent object without overwriting a concurrent create", async () => {
  const store = makeObservationStore({ bucket, object }, "fixture-token", {
    fetcher(url, options) {
      if (options.method === "GET") return response(404);
      assert.equal(new URL(url).searchParams.get("ifGenerationMatch"), "0");
      return response(200, { generation: "7" });
    },
  });
  assert.deepEqual(await store.readForUpdate(), { data: null, generation: "0" });
  assert.equal(await store.replace(data, "0"), true);
});

test("rejects an existing generation with JSON null", async () => {
  const methods = [];
  const store = makeObservationStore({ bucket, object }, "fixture-token", {
    fetcher(url, options) {
      methods.push(options.method);
      return new URL(url).searchParams.has("fields")
        ? response(200, { generation: "7" }) : response(200, null);
    },
  });
  await assert.rejects(store.readForUpdate(), /existing observation/);
  assert.deepEqual(methods, ["GET", "GET"]);
});

test("fails closed on credential errors, redirects, oversized data and invalid object names", async () => {
  for (const reply of [() => response(403), () => response(302), () => response(200, { data: "x".repeat(9_000) })]) {
    const store = makeObservationStore({ bucket, object }, "fixture-token", { fetcher: reply });
    await assert.rejects(store.read());
  }
  assert.throws(() => makeObservationStore({ bucket: "example.com/?", object }, "fixture-token"));
  assert.throws(() => makeObservationStore({ bucket, object: "../other" }, "fixture-token"));
  assert.throws(() => makeObservationStore({ bucket, object }, "token\nInjected: field"));
});
