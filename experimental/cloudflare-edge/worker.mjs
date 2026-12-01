// Experimental Cloudflare edge for the anonymous, read-only Watchtower service.
// Configuration contains only the dedicated canary origin and invoker identity.
// The short-lived Google ID token never enters logs, HTTP responses, R2, or Git.
const JWKS = "https://www.googleapis.com/oauth2/v3/certs";
const JWKS_MAX_AGE = 300;
let keyCache=null;
const RECORD = "origin-identity";
const WATERMARK = "origin-rotation-watermark-v1";
const REPLAY = "refresh-replay-v1";
const REPLAY_BUDGET = Object.freeze({minute:12,day:288});
const REFRESH = "/__edge/refresh";
const MAX_TOKEN = 8192;
// Optional isolated diagnostic binding: fixed categories only. Never record
// tokens, token fingerprints, headers, claims, IPs, URLs or raw errors.
const DIAG_STAGES=new Set(["edge_prefilter","edge_signature","object_prefilter","object_signature","object_rotation","edge_result"]);
const DIAG_REASONS=new Set(["invalid_token","bad_base64","invalid_header","invalid_origin","issuer_mismatch",
  "audience_mismatch","subject_mismatch","email_mismatch","invalid_time","issuance_too_old","issuance_in_future",
  "insufficient_lifetime","lifetime_invalid","identity_age_exceeded","not_yet_valid","decode_failed",
  "key_fetch_failed","key_service_unavailable","key_response_invalid","unknown_key","key_import_failed",
  "verify_failed","invalid_signature","accepted","duplicate","superseded","rate_limited","unavailable","internal_error",
  "rejected"]);
export function refreshDiagnostic(env,stage,reason){
  if(!DIAG_STAGES.has(stage))return;
  const safe=DIAG_REASONS.has(reason)?reason:"internal_error";
  try{env.REFRESH_DIAGNOSTICS?.writeDataPoint({indexes:["refresh-v1"],blobs:[stage,safe],doubles:[1]});}
  catch{/* Telemetry cannot authorize a request or prevent an otherwise valid renewal. */}
}
// Optional public aggregate telemetry. Only fixed labels and numeric counters
// are emitted. Storage is authoritative; Analytics Engine can lose/sample
// events. Rejected eligible traffic is sampled to limit extra write costs.
const PUBLIC_RESULTS=new Set(["ip_limited","global_limited","admission_unavailable",
  "origin_auth_denied","origin_redirect","origin_unavailable","upstream_2xx",
  "upstream_304","upstream_4xx","upstream_5xx","upstream_other"]);
const REJECT_SAMPLE=32;
function publicResultDiagnostic(env,reason,admitted){
  if(!PUBLIC_RESULTS.has(reason))return;
  try{
    const sink=env.EDGE_DIAGNOSTICS;
    if(!sink)return;
    if(!admitted&&Math.random()>=1/REJECT_SAMPLE)return;
    sink.writeDataPoint({indexes:["public-result-v1"],blobs:[reason],
      doubles:[admitted?1:REJECT_SAMPLE]});
  }catch{/* Best-effort telemetry cannot change an HTTP result. */}
}
function admissionDiagnostic(env,weight,next){
  // Called only after the reservation transaction completes successfully.
  if(!WEIGHTS.has(weight)||!next||
     !Number.isSafeInteger(next.minuteUnits)||next.minuteUnits<weight||next.minuteUnits>ORIGIN_BUDGET.minute||
     !Number.isSafeInteger(next.dayUnits)||next.dayUnits<next.minuteUnits||next.dayUnits>ORIGIN_BUDGET.day||
     !Number.isSafeInteger(next.minute)||next.minute<0||
     !Number.isSafeInteger(next.day)||next.day!==Math.floor(next.minute/1440))return;
  try{env.EDGE_DIAGNOSTICS?.writeDataPoint({indexes:["admission-v1"],blobs:["reserved"],
    doubles:[weight,next.minuteUnits,next.dayUnits,next.minute,next.day]});}catch{/* Reservation still stands. */}
}
function diagnosticReason(error){
  return DIAG_REASONS.has(error?.diagnostic)?error.diagnostic:
    DIAG_REASONS.has(error?.message)?error.message:"internal_error";
}
function timeError(diagnostic){
  const error=Error("invalid_time");error.diagnostic=diagnostic;return error;
}
const TOKEN_MARGIN = 120;
const NEW_IDENTITY_MAX_ISSUANCE_AGE = 600;
function freshIssuance(claims,now){return claims.iat>=now-NEW_IDENTITY_MAX_ISSUANCE_AGE;}
// A deployment can shorten the signed credential's useful lifetime but cannot
// extend it beyond the reviewed ceiling or Google expiration safety margin.
const MAX_IDENTITY_AGE = 3600;
export function identityMaxAge(env){
  const raw=env.ORIGIN_IDENTITY_MAX_AGE_SECONDS;
  if(raw===undefined)return MAX_IDENTITY_AGE;
  if(typeof raw!=="string"||!/^[1-9][0-9]{0,3}$/.test(raw))throw Error("invalid_identity_age");
  const n=Number(raw);
  if(n<30||n>MAX_IDENTITY_AGE)throw Error("invalid_identity_age");
  return n;
}
function usableUntil(record,env){
  return Math.min(record.exp-TOKEN_MARGIN,record.iat+identityMaxAge(env));
}
// Experimental ceilings; tune against measured demand before production cutover.
const ADMISSION = "origin-admission-v1";
const ROTATION = "refresh-admission-v1";
const ORIGIN_BUDGET = Object.freeze({minute:600,day:40000});
const REFRESH_BUDGET = Object.freeze({minute:6,day:288});
const WEIGHTS = new Set([1,2,4,8]);
// A deployment may select lower limits for a bounded canary test; it cannot
// exceed the reviewed ceiling. Malformed settings fail closed.
export function originLimits(env){
  const read=(name,maximum)=>{
    const raw=env[name];
    if(raw===undefined)return maximum;
    if(typeof raw!=="string"||!(/^[1-9][0-9]{0,5}$/).test(raw))throw Error("invalid_budget_config");
    const n=Number(raw);
    if(n>maximum)throw Error("invalid_budget_config");
    return n;
  };
  const minute=read("ORIGIN_MINUTE_UNITS",ORIGIN_BUDGET.minute);
  const day=read("ORIGIN_DAY_UNITS",ORIGIN_BUDGET.day);
  if(day<minute)throw Error("invalid_budget_config");
  return {minute,day};
}
export function originWeight(path){
  if(path.endsWith(".pdf")||path.endsWith(".xlsx"))return 8;
  if(path==="/snapshot.json"||path==="/api/state"||path==="/county-snapshot.json")return 4;
  if(path.endsWith(".csv"))return 2;
  return 1;
}
// Fixed UTC windows; a burst may cross a window boundary. Keep one bounded
// durable record per budget instead of writing a row per visitor or window.
export function nextAdmission(previous,weight,limits,now){
  if(!Number.isSafeInteger(now)||now<0||!Number.isSafeInteger(weight)||weight<1||
    !Number.isSafeInteger(limits.minute)||!Number.isSafeInteger(limits.day)||
    limits.minute<1||limits.day<limits.minute)throw Error("invalid_budget");
  const minute=Math.floor(now/60),day=Math.floor(now/86400);
  if(previous!==undefined&&previous!==null){
    if(!["minute","day","minuteUnits","dayUnits"].every(k=>Number.isSafeInteger(previous[k])&&previous[k]>=0)||
      previous.minute>minute||previous.day>day||Math.floor(previous.minute/1440)!==previous.day||
      previous.minuteUnits>previous.dayUnits)throw Error("invalid_budget_state");
  }
  const minuteUnits=previous?.minute===minute?previous.minuteUnits:0;
  const dayUnits=previous?.day===day?previous.dayUnits:0;
  if(dayUnits+weight>limits.day)return {allowed:false,retry:Math.max(1,(day+1)*86400-now)};
  if(minuteUnits+weight>limits.minute)return {allowed:false,retry:Math.max(1,(minute+1)*60-now)};
  return {allowed:true,next:{minute,day,minuteUnits:minuteUnits+weight,dayUnits:dayUnits+weight}};
}
async function reserve(tx,key,weight,limits,now){
  const decision=nextAdmission(await tx.get(key),weight,limits,now);
  if(decision.allowed)await tx.put(key,decision.next);
  return decision;
}
function throttled(decision){
  return output(429,"Too many requests",{"Retry-After":String(decision.retry)});
}
// Match the security policy currently enforced at the Google load balancer.
const EDGE_SECURITY = {"Strict-Transport-Security":"max-age=31536000; includeSubDomains",
  "Permissions-Policy":"geolocation=(), camera=(), microphone=()"};
const PATHS = new Map([
  ["/", []], ["/healthz", []], ["/api/state", []], ["/api/summary", []],
  ["/counties", []], ["/county", ["slug"]], ["/source", ["id"]],
  ["/api/county-profile", ["slug", "revision"]],
  ["/mngac", ["standard", "county", "view"]], ["/mngac.json", ["standard"]],
  ["/mngac.csv", ["standard"]], ["/snapshot.json", []], ["/snapshot.csv", []],
  ["/snapshot.xlsx", []], ["/county-profiles.csv", []], ["/parcel-sources.csv", []],
  ["/county-snapshot.json", ["slug"]], ["/county-snapshot.csv", ["slug"]],
  ["/county-snapshot.xlsx", ["slug"]], ["/county-profile.pdf", ["slug"]]
]);
const RESPONSE_HEADERS = [
  "content-type", "content-disposition", "cache-control", "etag", "last-modified",
  "vary", "content-security-policy", "x-content-type-options", "x-frame-options",
  "referrer-policy", "permissions-policy", "cross-origin-resource-policy",
  "cross-origin-opener-policy", "cross-origin-embedder-policy"
];
function output(status, body = null, more = {}) {
  return new Response(body, {status, headers:{"Cache-Control":"no-store",
    "Content-Type":"text/plain; charset=utf-8","X-Content-Type-Options":"nosniff",
    "X-Robots-Tag":"noindex, nofollow","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'",...EDGE_SECURITY,...more}});
}
function origin(env) {
  const u=new URL(env.ORIGIN);
  if(u.protocol!=="https:"||!u.hostname.endsWith(".run.app")||
    u.username||u.password||u.port||u.pathname!=="/"||u.search||u.hash||
    u.origin!==env.ORIGIN)throw Error("invalid_origin");
  return u.origin;
}
export function publicTarget(url, env) {
  const u=new URL(url);
  if (u.pathname.length>180 || u.search.length>2048) return null;
  const params=PATHS.get(u.pathname);
  if (!params && !/^\/assets\/[a-z0-9-]+-[0-9a-f]{12}\.(?:png|webp)$/.test(u.pathname)) return null;
  const seen=new Set(),forward=new URLSearchParams();
  // Standard tracking labels are never sent to the origin. Keep all other
  // query validation strict; in particular, no arbitrary parameters or URLs.
  const tracking=new Set(["utm_source","utm_medium","utm_campaign","utm_term","utm_content","utm_id"]);
  let stripped=false;
  for(const [key,value] of u.searchParams){
    if(seen.has(key)||value.length>256||/[\u0000-\u001f\u007f]/.test(value))return null;
    seen.add(key);
    if(tracking.has(key)){stripped=true;continue;}
    if(!params?.includes(key))return null;
    forward.append(key,value);
  }
  const query=stripped?(forward.size?"?"+forward.toString():""):u.search;
  // Cloud Run reserves /healthz at run.app; use the application alias.
  return origin(env)+(u.pathname==="/healthz"?"/api/health":u.pathname)+query;
}
function bytes(s) {
  if(!/^[A-Za-z0-9_-]+$/.test(s)||s.length%4===1)throw Error("bad_base64");
  return Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/").padEnd(Math.ceil(s.length/4)*4,"=")), c=>c.charCodeAt(0));
}
function decode(s){return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes(s)));}
function parseIdentityCandidate(token,env,now,{allowOlderRetryCandidate=false}={}){
  if(typeof token!=="string"||token.length>MAX_TOKEN)throw Error("invalid_token");
  const segments=token.split(".");
  if(segments.length!==3)throw Error("invalid_token");
  let header,claims;
  try{header=decode(segments[0]);claims=decode(segments[1]);}catch{throw Error("decode_failed");}
  if(header.alg!=="RS256"||typeof header.kid!=="string"||!header.kid||header.kid.length>128||
      header.crit!==undefined)throw Error("invalid_header");
  if(!["https://accounts.google.com","accounts.google.com"].includes(claims.iss))throw Error("issuer_mismatch");
  if(claims.aud!==origin(env))throw Error("audience_mismatch");
  if(typeof env.INVOKER_SUB!=="string"||!/^[0-9]{10,32}$/.test(env.INVOKER_SUB)||claims.sub!==env.INVOKER_SUB)throw Error("subject_mismatch");
  if(claims.email!==undefined&&(claims.email!==env.INVOKER_EMAIL||claims.email_verified!==true))throw Error("email_mismatch");
  // New identities retain the ten-minute issuance threshold. An older
  // candidate may reach signature verification only to test exact retry
  // eligibility against durable state. It cannot install a new identity.
  if(!Number.isInteger(claims.iat)||!Number.isInteger(claims.exp))throw timeError("invalid_time");
  if(claims.iat>now+60)throw timeError("issuance_in_future");
  if(!allowOlderRetryCandidate&&!freshIssuance(claims,now))throw timeError("issuance_too_old");
  if(claims.exp<=now+TOKEN_MARGIN)throw timeError("insufficient_lifetime");
  if(claims.exp-claims.iat>3700||claims.exp<=claims.iat)throw timeError("lifetime_invalid");
  if(usableUntil(claims,env)<=now)throw timeError("identity_age_exceeded");
  if(claims.nbf!==undefined&&(!Number.isInteger(claims.nbf)||claims.nbf>now+60))throw timeError("not_yet_valid");
  return {segments,header,claims};
}
export async function verifyGoogleToken(token,env,{now=Math.floor(Date.now()/1000),fetcher=fetch,useCache=false,allowOlderRetryCandidate=false}={}){
  const {segments,header,claims}=parseIdentityCandidate(token,env,now,{allowOlderRetryCandidate});
  // No token or attacker-controlled URL is sent to the certificate service.
  let jwks;
  // Cache only parsed public key material, never credentials, fetch promises,
  // or response streams. Unknown keys fail closed until the bounded cache expires.
  if(useCache&&keyCache&&keyCache.fetcher===fetcher&&keyCache.loaded<=now&&keyCache.until>now){
    jwks=keyCache.jwks;
  }else{
    let response;
    try{response=await fetcher(JWKS,{redirect:"manual",signal:AbortSignal.timeout(5000)});}catch{throw Error("key_fetch_failed");}
    if(response.status!==200)throw Error("key_service_unavailable");
    try{
      const raw=await response.text();
      if(raw.length>65536)throw Error("key_response_invalid");
      jwks=JSON.parse(raw);
    }catch{throw Error("key_response_invalid");}
    if(!jwks||!Array.isArray(jwks.keys)||jwks.keys.length<1||jwks.keys.length>64)throw Error("key_response_invalid");
    if(useCache)keyCache={jwks,fetcher,loaded:now,until:now+JWKS_MAX_AGE};
  }
  const jwk=jwks.keys.find(k=>k&&k.kid===header.kid&&k.kty==="RSA"&&k.alg==="RS256"&&k.use==="sig");
  if(!jwk)throw Error("unknown_key");
  let key,verified;
  try{key=await crypto.subtle.importKey("jwk",jwk,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);}catch{throw Error("key_import_failed");}
  try{verified=await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,bytes(segments[2]),new TextEncoder().encode(segments[0]+"."+segments[1]));}catch{throw Error("verify_failed");}
  if(!verified)throw Error("invalid_signature");
  return {token,iat:claims.iat,exp:claims.exp,aud:claims.aud,sub:claims.sub};
}
function currentRecord(record,env,now){
  return !!record&&typeof record.token==="string"&&record.token.length<=MAX_TOKEN&&
    record.aud===env.ORIGIN&&record.sub===env.INVOKER_SUB&&Number.isSafeInteger(record.iat)&&
    Number.isSafeInteger(record.exp)&&record.iat<=now+60&&record.exp>record.iat&&
    record.exp-record.iat<=3700&&usableUntil(record,env)>now;
}
async function rotationStamp(record){
  if(!record||!Number.isSafeInteger(record.iat)||record.iat<0||
    typeof record.aud!=="string"||typeof record.sub!=="string"||
    typeof record.token!=="string"||!record.token||record.token.length>MAX_TOKEN)
    throw Error("invalid_rotation_state");
  const bytes=new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(record.token)));
  const fingerprint=Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
  return {iat:record.iat,aud:record.aud,sub:record.sub,fingerprint};
}
async function readWatermark(tx,record){
  const existing=await tx.get(WATERMARK);
  if(existing!==undefined){
    if(!existing||!Number.isSafeInteger(existing.iat)||existing.iat<0||
      typeof existing.aud!=="string"||typeof existing.sub!=="string"||
      typeof existing.fingerprint!=="string"||!/^[0-9a-f]{64}$/.test(existing.fingerprint))
      throw Error("invalid_rotation_state");
    return existing;
  }
  // Upgrade legacy state without deleting its last accepted issuance time.
  if(record){
    const stamp=await rotationStamp(record);
    await tx.put(WATERMARK,stamp);
    return stamp;
  }
  return null;
}
function classifyRotation(stamp,previous,record,candidate,env,now){
  if(!previous)return "new";
  // An intentional origin/identity change requires a separate reviewed
  // namespace, not automatic watermark reset or credential reuse.
  if(previous.aud!==stamp.aud||previous.sub!==stamp.sub||previous.iat>stamp.iat)return "rejected";
  if(previous.iat<stamp.iat)return "new";
  if(previous.fingerprint!==stamp.fingerprint)return "rejected";
  if(!currentRecord(record,env,now)||record.token!==candidate)return "rejected";
  return "duplicate";
}
// Durable Object has no public route. Only the outer Worker can call its stub.
export class OriginIdentity {
  constructor(state,env){this.state=state;this.env=env;this.verifying=0;}
  async fetch(request){
    const path=new URL(request.url).pathname;
    if(path==="/rotate"&&request.method==="POST"){
      const candidate=request.headers.get("Authorization")?.match(/^Bearer ([A-Za-z0-9_.-]+)$/)?.[1];
      let claims,stamp;
      try{
        claims=parseIdentityCandidate(candidate,this.env,Math.floor(Date.now()/1000),{allowOlderRetryCandidate:true}).claims;
        stamp=await rotationStamp({...claims,token:candidate});
      }catch(error){refreshDiagnostic(this.env,"object_prefilter",diagnosticReason(error));return output(401,"Invalid origin identity");}
      // The outer Worker already verifies the signature, but the object must
      // independently verify every new identity before it is committed.
      if(this.verifying>=2){refreshDiagnostic(this.env,"object_rotation","rate_limited");return output(429,"Too many refresh attempts",{"Retry-After":"10"});}
      this.verifying++;
      try{
        const pre=await this.state.storage.transaction(async tx=>{
          const now=Math.floor(Date.now()/1000),record=await tx.get(RECORD);
          const previous=await readWatermark(tx,record);
          const kind=classifyRotation(stamp,previous,record,candidate,this.env,now);
          if(kind==="rejected")return {kind};
          // This is the only age exception: a byte-identical, currently
          // usable credential already verified and committed. Never install
          // a previously unseen older candidate, even if its signature is valid.
          if(kind==="new"&&!freshIssuance(claims,now))return {kind:"stale_new"};
          // Exact, still-valid, previously verified tokens are idempotent.
          // They cannot use up the separate allowance for new identities.
          const budget=kind==="duplicate"?REPLAY_BUDGET:REFRESH_BUDGET;
          const key=kind==="duplicate"?REPLAY:ROTATION;
          return {kind,decision:await reserve(tx,key,1,budget,now)};
        });
        if(pre.kind==="rejected"){refreshDiagnostic(this.env,"object_rotation","superseded");return output(409,"Superseded origin identity");}
        if(pre.kind==="stale_new"){refreshDiagnostic(this.env,"object_rotation","issuance_too_old");return output(401,"Invalid origin identity");}
        if(!pre.decision.allowed){refreshDiagnostic(this.env,"object_rotation","rate_limited");return throttled(pre.decision);}
        if(pre.kind==="duplicate"){refreshDiagnostic(this.env,"object_rotation","duplicate");return output(204);}
        let value;
        try{value=await verifyGoogleToken(candidate,this.env,{useCache:true});}
        catch(error){refreshDiagnostic(this.env,"object_signature",diagnosticReason(error));return output(401,"Invalid origin identity");}
        // Re-read inside the final transaction: another rotation may have
        // completed while key verification was awaiting I/O.
        const result=await this.state.storage.transaction(async tx=>{
          const now=Math.floor(Date.now()/1000),record=await tx.get(RECORD);
          if(!currentRecord(value,this.env,now))return "rejected";
          const previous=await readWatermark(tx,record);
          const kind=classifyRotation(stamp,previous,record,candidate,this.env,now);
          if(kind==="rejected"||kind==="duplicate")return kind;
          if(!freshIssuance(value,now))return "rejected";
          await tx.put(WATERMARK,stamp);
          await tx.put(RECORD,value);
          await tx.setAlarm(usableUntil(value,this.env)*1000);
          return "new";
        });
        refreshDiagnostic(this.env,"object_rotation",result==="new"?"accepted":result==="duplicate"?"duplicate":"superseded");
        const accepted=result==="new"||result==="duplicate";
        return output(accepted?204:409,accepted?null:"Superseded origin identity");
      }catch{refreshDiagnostic(this.env,"object_rotation","unavailable");return output(503,"Refresh unavailable");}
      finally{this.verifying--;}
    }
    if(path==="/admit"&&request.method==="POST"){
      const weight=Number(request.headers.get("X-Origin-Weight"));
      if(!WEIGHTS.has(weight))return output(400,"Invalid admission weight");
      const result=await this.state.storage.transaction(async tx=>{
        const now=Math.floor(Date.now()/1000),record=await tx.get(RECORD);
        if(!currentRecord(record,this.env,now))return {missing:true};
        const decision=await reserve(tx,ADMISSION,weight,originLimits(this.env),now);
        return decision.allowed?{record,next:decision.next}:decision;
      });
      if(result.missing)return output(503,"Origin identity unavailable");
      if(!result.record)return throttled(result);
      admissionDiagnostic(this.env,weight,result.next);
      return new Response(JSON.stringify(result.record),{headers:{"Content-Type":"application/json","Cache-Control":"no-store"}});
    }
    return output(404,"Not found");
  }
  async alarm(){
    await this.state.storage.transaction(async tx=>{
      const prev=await tx.get(RECORD);
      if(!prev)return;
      await readWatermark(tx,prev);
      if(!currentRecord(prev,this.env,Math.floor(Date.now()/1000)))await tx.delete(RECORD);
      else await tx.setAlarm(usableUntil(prev,this.env)*1000);
    });
  }
}
async function admittedToken(stub,env,weight){
  const r=await stub.fetch("https://relay.internal/admit",{method:"POST",headers:{"X-Origin-Weight":String(weight)}});
  if(r.status===429){
    const retry=Number(r.headers.get("Retry-After"));
    if(!Number.isInteger(retry)||retry<1||retry>86400)throw Error("invalid_retry");
    return {retry};
  }
  if(!r.ok)throw Error("identity_unavailable");
  const record=await r.json();
  if(!currentRecord(record,env,Math.floor(Date.now()/1000)))throw Error("identity_unavailable");
  return {token:record.token};
}
export default {async fetch(request,env){
  const u=new URL(request.url),m=request.method;
  let publicEligible=false,hasAdmission=false;
  const finish=(response,reason)=>{
    if(publicEligible)publicResultDiagnostic(env,reason,hasAdmission);
    return response;
  };
  try{
    const ip=request.headers.get("CF-Connecting-IP");
    if(!ip)return output(400,"Client address unavailable");
    if(u.pathname===REFRESH){
      if(m!=="POST"||u.search)return output(404,"Not found");
      const auth=request.headers.get("Authorization");
      if(!auth||auth.length>MAX_TOKEN+7||!/^Bearer [A-Za-z0-9_.-]+$/.test(auth)){console.warn("watchtower_canary_auth","header_missing_or_invalid");return output(401,"Invalid origin identity");}
      if(!(await env.REFRESH_LIMIT.limit({key:ip})).success)return output(429,"Too many requests",{"Retry-After":"60"});
      // Reject obviously invalid claims before contacting the shared identity object.
      // The Durable Object still verifies the signature; this is only a cheap prefilter.
      try{parseIdentityCandidate(auth.slice(7),env,Math.floor(Date.now()/1000),{allowOlderRetryCandidate:true});}
      catch(error){refreshDiagnostic(env,"edge_prefilter",diagnosticReason(error));return output(401,"Invalid origin identity");}
      // Verify before spending shared-object capacity. The object also checks
      // the signature and maintains a separate persistent refresh budget.
      try{await verifyGoogleToken(auth.slice(7),env,{useCache:true,allowOlderRetryCandidate:true});}
      catch(error){refreshDiagnostic(env,"edge_signature",diagnosticReason(error));return output(401,"Invalid origin identity");}
      const stub=env.IDENTITY.get(env.IDENTITY.idFromName("origin"));
      const r=await stub.fetch("https://relay.internal/rotate",{method:"POST",headers:{"Authorization":auth}});
      refreshDiagnostic(env,"edge_result",r.status===204?"accepted":r.status===409?"superseded":r.status===429?"rate_limited":r.status===503?"unavailable":"rejected");
      // Never forward a response body from the identity object to the Internet.
      if(r.status===429){
        const retry=Number(r.headers.get("Retry-After"));
        if(!Number.isInteger(retry)||retry<1||retry>86400)throw Error("invalid_retry");
        return throttled({retry});
      }
      return output(r.status===204?204:r.status===409?409:r.status===503?503:401,null);
    }
    if(m!=="GET"&&m!=="HEAD")return output(405,"Method not allowed",{Allow:"GET, HEAD"});
    const target=publicTarget(request.url,env);
    if(!target)return output(404,"Not found");
    publicEligible=true;
    if(!(await env.PUBLIC_LIMIT.limit({key:ip})).success)return finish(output(429,"Too many requests",{"Retry-After":"60"}),"ip_limited");
    const stub=env.IDENTITY.get(env.IDENTITY.idFromName("origin"));
    // Every origin fetch, including HEAD and assets, consumes admission.
    // There is no per-isolate token memo that can bypass the shared budget.
    const admitted=await admittedToken(stub,env,originWeight(u.pathname));
    if(admitted.retry)return finish(throttled(admitted),"global_limited");
    hasAdmission=true;
    const token=admitted.token;
    // Forward neither caller identity, cookies, forwarding headers, nor request body.
    const headers=new Headers({"Authorization":"Bearer "+token,"Accept-Encoding":"identity"});
    for(const name of ["Accept","If-None-Match","If-Modified-Since"]){
      const value=request.headers.get(name);
      if(value&&value.length<=1024)headers.set(name,value);
    }
    const upstream=await fetch(target,{method:m,headers,redirect:"manual",cache:"no-store",signal:AbortSignal.timeout(25000)});
    if(upstream.status===401||upstream.status===403){await upstream.body?.cancel();return finish(output(503,"Origin unavailable"),"origin_auth_denied");}
    if(upstream.status>=300&&upstream.status<400&&upstream.status!==304){await upstream.body?.cancel();return finish(output(502,"Unexpected origin response"),"origin_redirect");}
    const outgoing=new Headers();
    for(const name of RESPONSE_HEADERS){const value=upstream.headers.get(name);if(value!==null)outgoing.set(name,value);}
    outgoing.set("X-Content-Type-Options","nosniff");
    for(const [name,value] of Object.entries(EDGE_SECURITY))outgoing.set(name,value);
    // Keep dynamic responses fresh; only the application's immutable brand assets may cache.
    const cacheableAsset = u.pathname.startsWith("/assets/") && (upstream.ok || upstream.status === 304);
    if (!cacheableAsset) outgoing.set("Cache-Control", "no-store");
    outgoing.set("X-Robots-Tag","noindex, nofollow"); // canary only; review before production
    const status=upstream.status;
    const reason=status===304?"upstream_304":status>=200&&status<300?"upstream_2xx":
      status>=400&&status<500?"upstream_4xx":status>=500&&status<600?"upstream_5xx":"upstream_other";
    return finish(new Response(m==="HEAD"||status===304||status===204?null:upstream.body,{status,headers:outgoing}),reason);
  }catch{return finish(output(503,"Origin unavailable"),hasAdmission?"origin_unavailable":"admission_unavailable");}
}};
