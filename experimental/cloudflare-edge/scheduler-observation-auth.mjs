import { createPublicKey, verify } from "node:crypto";
import { boundedJson } from "./report-auth.mjs";

const KEY_ENDPOINT = "https://www.googleapis.com/oauth2/v3/certs";
let cachedKeys;

function decodeJson(segment) {
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Buffer.from(segment, "base64url")));
}

async function keysAt(now, fetcher) {
  if (cachedKeys?.fetcher === fetcher && cachedKeys.at <= now && now - cachedKeys.at < 300) return cachedKeys.keys;
  const result = await boundedJson(KEY_ENDPOINT, { method: "GET" }, { fetcher, max: 65_536 });
  const keys = result.data?.keys;
  if (result.status !== 200 || !Array.isArray(keys) || keys.length === 0 || keys.length > 64) throw new Error("push keys unavailable");
  cachedKeys = { at: now, fetcher, keys };
  return keys;
}

// Pub/Sub can reuse a valid Google identity token. Exactly-once observation
// handling uses the authenticated native event identity and Storage generation.
export async function verifySchedulerPushToken(authorization, { audience, subject, email }, {
  clock = Date.now, fetcher = fetch,
} = {}) {
  const now = Math.floor(clock() / 1000);
  if (!Number.isSafeInteger(now) || typeof authorization !== "string" || authorization.length > 8_199 ||
      !/^Bearer [A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(authorization)) return false;
  try {
    const segments = authorization.slice(7).split(".");
    const header = decodeJson(segments[0]);
    const claims = decodeJson(segments[1]);
    if (header?.alg !== "RS256" || typeof header.kid !== "string" || !/^[A-Za-z0-9_-]{1,128}$/.test(header.kid) ||
        header.crit !== undefined || !["accounts.google.com", "https://accounts.google.com"].includes(claims?.iss) ||
        !audience || claims.aud !== audience || !subject || claims.sub !== subject || !email || claims.email !== email ||
        claims.email_verified !== true || !Number.isSafeInteger(claims.iat) || !Number.isSafeInteger(claims.exp) ||
        claims.iat > now + 30 || claims.exp <= now || claims.exp <= claims.iat || claims.exp - claims.iat > 3_700 ||
        (claims.nbf !== undefined && (!Number.isSafeInteger(claims.nbf) || claims.nbf > now + 30))) return false;
    const keys = await keysAt(now, fetcher);
    const matches = keys.filter(key => key?.kid === header.kid && key.kty === "RSA" && key.alg === "RS256" && key.use === "sig");
    if (matches.length !== 1) return false;
    const key = createPublicKey({ key: matches[0], format: "jwk" });
    const verified = verify("RSA-SHA256", Buffer.from(`${segments[0]}.${segments[1]}`), key, Buffer.from(segments[2], "base64url"));
    const end = Math.floor(clock() / 1000);
    return verified && end >= now && end < claims.exp;
  } catch {
    return false;
  }
}
