import { boundedJson } from "./report-auth.mjs";

const ORIGIN = "https://storage.googleapis.com";
const MAX_OBSERVATION_BYTES = 8_192;
const GENERATION = /^[1-9][0-9]{0,19}$/;

export function validateObservationLocation({ bucket, object }) {
  if (typeof bucket !== "string" || !/^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$/.test(bucket) ||
      typeof object !== "string" || object.length > 128 ||
      !/^[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*\.json$/.test(object)) {
    throw new Error("invalid observation location");
  }
  return { bucket, object };
}

export function makeObservationStore(location, token, { fetcher = fetch, ms = 5_000, clock = Date.now } = {}) {
  const { bucket, object } = validateObservationLocation(location);
  if (typeof token !== "string" || !/^[A-Za-z0-9_.~-]{1,8192}$/.test(token) ||
      !Number.isSafeInteger(ms) || ms < 1 || ms > 12_000) throw new Error("invalid observation transport");
  const deadline = clock() + ms;
  const resource = `${ORIGIN}/storage/v1/b/${bucket}/o/${encodeURIComponent(object)}`;
  const upload = `${ORIGIN}/upload/storage/v1/b/${bucket}/o`;
  const headers = { Authorization: `Bearer ${token}`, Accept: "application/json" };

  function request(url, options) {
    const remaining = deadline - clock();
    if (!Number.isSafeInteger(remaining) || remaining < 1 || remaining > ms) throw new Error("observation deadline");
    return boundedJson(url, { ...options, headers: { ...headers, ...options.headers } }, {
      fetcher, ms: remaining, max: MAX_OBSERVATION_BYTES,
    });
  }

  async function readAtGeneration(generation) {
    const query = generation === undefined ? "?alt=media" : `?alt=media&generation=${generation}`;
    const result = await request(resource + query, { method: "GET" });
    if (result.status !== 200) throw new Error("observation unavailable");
    return result.data;
  }

  return {
    read: () => readAtGeneration(),
    async readForUpdate() {
      const result = await request(resource + "?fields=generation", { method: "GET" });
      if (result.status === 404) return { generation: "0", data: null };
      const generation = result.data?.generation;
      if (result.status !== 200 || typeof generation !== "string" || !GENERATION.test(generation)) {
        throw new Error("observation generation unavailable");
      }
      const data = await readAtGeneration(generation);
      if (data === null) throw new Error("existing observation must not be null");
      return { generation, data };
    },
    async replace(data, generation) {
      if (typeof generation !== "string" || (generation !== "0" && !GENERATION.test(generation))) {
        throw new Error("invalid observation generation");
      }
      const body = JSON.stringify(data);
      if (Buffer.byteLength(body) > MAX_OBSERVATION_BYTES) throw new Error("observation payload exceeds bound");
      const query = new URLSearchParams({ uploadType: "media", name: object, ifGenerationMatch: generation, fields: "generation" });
      const result = await request(`${upload}?${query}`, { method: "POST", headers: { "Content-Type": "application/json" }, body });
      if (result.status === 412) return false;
      if (result.status !== 200 || typeof result.data?.generation !== "string" || !GENERATION.test(result.data.generation)) {
        throw new Error("observation commit unconfirmed");
      }
      return true;
    },
  };
}
