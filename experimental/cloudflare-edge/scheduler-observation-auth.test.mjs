import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import test from "node:test";
import { verifySchedulerPushToken } from "./scheduler-observation-auth.mjs";

const now = 1_796_150_000;
const identity = {
  audience: "https://fixture.run.app",
  subject: "123456789012345678901",
  email: ["fixture-push", "sample-project.iam.gserviceaccount.com"].join("@"),
};
const claims = {
  iss: "https://accounts.google.com", aud: identity.audience, sub: identity.subject, email: identity.email,
  email_verified: true, iat: now - 1_500, exp: now + 1_500,
};
const encode = value => Buffer.from(JSON.stringify(value)).toString("base64url");

test("Auth verifies Google signature, signed scope, and expiry while allowing valid token reuse", async () => {
  const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
  const header = { alg: "RS256", kid: "fixture-key" };
  const key = { ...publicKey.export({ format: "jwk" }), ...header, use: "sig" };
  const signed = patch => {
    const input = `${encode(header)}.${encode({ ...claims, ...patch })}`;
    return `Bearer ${input}.${sign("RSA-SHA256", Buffer.from(input), privateKey).toString("base64url")}`;
  };
  let calls = 0;
  const opts = {
    clock: () => now * 1_000,
    fetcher: (url, request) => {
      calls++;
      assert.equal(url, "https://www.googleapis.com/oauth2/v3/certs");
      assert.equal(request.redirect, "manual");
      return Response.json({ keys: [key] });
    },
  };
  for (const patch of [
    { iss: "https://issuer.invalid" }, { aud: "https://other.run.app" }, { sub: "1111111111111111111" },
    { email: ["other", "sample-project.iam.gserviceaccount.com"].join("@") }, { email_verified: false }, { exp: now },
    { iat: now + 60 }, { nbf: now + 60 },
  ]) assert.equal(await verifySchedulerPushToken(signed(patch), identity, opts), false);
  assert.equal(calls, 0);
  const token = signed();
  assert.equal(await verifySchedulerPushToken(token, identity, opts), true);
  assert.equal(await verifySchedulerPushToken(token, identity, opts), true);
  const [h, p, signature] = token.split(".");
  const tampered = `${h}.${p}.${signature[0] === "A" ? "B" : "A"}${signature.slice(1)}`;
  assert.equal(await verifySchedulerPushToken(tampered, identity, opts), false);
  assert.equal(calls, 1);
});
