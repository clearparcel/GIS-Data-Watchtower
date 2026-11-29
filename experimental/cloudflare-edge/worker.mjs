// Experimental Cloudflare edge for the anonymous, read-only Watchtower service.
// Configuration contains only the dedicated canary origin and invoker identity.
// The short-lived Google ID token never enters logs, HTTP responses, R2, or Git.
const JWKS = "https://www.googleapis.com/oauth2/v3/certs";
const RECORD = "origin-identity";
const REFRESH = "/__edge/refresh";
const MAX_TOKEN = 8192;
const TOKEN_MARGIN = 120;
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
    "X-Robots-Tag":"noindex, nofollow",...EDGE_SECURITY,...more}});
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
function parseIdentityCandidate(token,env,now){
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
  if(!Number.isInteger(claims.iat)||!Number.isInteger(claims.exp)||
      claims.iat>now+60||claims.iat<now-600||claims.exp<=now+TOKEN_MARGIN||
      claims.exp-claims.iat>3700||claims.exp<=claims.iat||
      (claims.nbf!==undefined&&(!Number.isInteger(claims.nbf)||claims.nbf>now+60)))
    throw Error("invalid_time");
  return {segments,header,claims};
}
export async function verifyGoogleToken(token,env,{now=Math.floor(Date.now()/1000),fetcher=fetch}={}){
  const {segments,header,claims}=parseIdentityCandidate(token,env,now);
  // No token or attacker-controlled URL is sent to the certificate service.
  let response;
  // Workers does not implement redirect:"error"; manual + exact status check
  // provides the same fail-closed policy without following any redirect.
  try{response=await fetcher(JWKS,{redirect:"manual",signal:AbortSignal.timeout(5000)});}catch{throw Error("key_fetch_failed");}
  if(response.status!==200)throw Error("key_service_unavailable");
  let jwks;
  try{jwks=await response.json();}catch{throw Error("key_response_invalid");}
  if(!jwks||!Array.isArray(jwks.keys))throw Error("key_response_invalid");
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
    record.aud===env.ORIGIN&&record.sub===env.INVOKER_SUB&&Number.isInteger(record.exp)&&
    record.exp>now+TOKEN_MARGIN;
}
// Durable Object has no public route. Only the outer Worker can call its stub.
export class OriginIdentity {
  constructor(state,env){this.state=state;this.env=env;}
  async fetch(request){
    const path=new URL(request.url).pathname;
    if(path==="/rotate"&&request.method==="POST"){
      let value;
      try{value=await verifyGoogleToken(request.headers.get("Authorization")?.match(/^Bearer ([A-Za-z0-9_.-]+)$/)?.[1],this.env);}
      catch(error){
        const safe=new Set(["invalid_token","bad_base64","invalid_header","invalid_origin","issuer_mismatch","audience_mismatch","subject_mismatch","email_mismatch","invalid_time","key_service_unavailable","unknown_key","invalid_signature","decode_failed","key_fetch_failed","key_response_invalid","key_import_failed","verify_failed"]);
        // Only a fixed diagnostic label; no credential, request header, claim, or error detail.
        console.warn("watchtower_canary_auth",safe.has(error?.message)?error.message:"internal_validation_error");
        return output(401,"Invalid origin identity");
      }
      const result=await this.state.storage.transaction(async tx=>{
        const prev=await tx.get(RECORD);
        if(prev&&prev.aud===value.aud&&prev.sub===value.sub){
          if(prev.iat>value.iat)return false;
          if(prev.iat===value.iat)return prev.token===value.token;
        }
        await tx.put(RECORD,value);
        await tx.setAlarm(value.exp*1000);
        return true;
      });
      return output(result?204:409,result?null:"Superseded origin identity");
    }
    if(path==="/get"&&request.method==="GET"){
      const record=await this.state.storage.get(RECORD);
      if(!currentRecord(record,this.env,Math.floor(Date.now()/1000)))return output(503,"Origin identity unavailable");
      return new Response(JSON.stringify(record),{headers:{"Content-Type":"application/json","Cache-Control":"no-store"}});
    }
    return output(404,"Not found");
  }
  async alarm(){
    await this.state.storage.transaction(async tx=>{
      const prev=await tx.get(RECORD);
      if(!prev)return;
      if(prev.exp*1000<=Date.now())await tx.delete(RECORD);
      else await tx.setAlarm(prev.exp*1000);
    });
  }
}
let memo=null;
async function currentToken(stub,env){
  const now=Math.floor(Date.now()/1000);
  if(memo&&memo.origin===env.ORIGIN&&memo.sub===env.INVOKER_SUB&&memo.until>now&&memo.exp>now+TOKEN_MARGIN)return memo.token;
  const r=await stub.fetch("https://relay.internal/get");
  if(!r.ok)throw Error("identity_unavailable");
  const record=await r.json();
  if(!currentRecord(record,env,now))throw Error("identity_unavailable");
  memo={token:record.token,exp:record.exp,until:now+15,origin:env.ORIGIN,sub:env.INVOKER_SUB};
  return record.token;
}
export default {async fetch(request,env){
  const u=new URL(request.url),m=request.method;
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
      try{parseIdentityCandidate(auth.slice(7),env,Math.floor(Date.now()/1000));}
      catch{return output(401,"Invalid origin identity");}
      const stub=env.IDENTITY.get(env.IDENTITY.idFromName("origin"));
      const r=await stub.fetch("https://relay.internal/rotate",{method:"POST",headers:{"Authorization":auth}});
      // Never forward a response body from the identity object to the Internet.
      return output(r.status===204?204:r.status===409?409:401,null);
    }
    if(m!=="GET"&&m!=="HEAD")return output(405,"Method not allowed",{Allow:"GET, HEAD"});
    const target=publicTarget(request.url,env);
    if(!target)return output(404,"Not found");
    if(!(await env.PUBLIC_LIMIT.limit({key:ip})).success)return output(429,"Too many requests",{"Retry-After":"60"});
    const stub=env.IDENTITY.get(env.IDENTITY.idFromName("origin"));
    const token=await currentToken(stub,env);
    // Forward neither caller identity, cookies, forwarding headers, nor request body.
    const headers=new Headers({"Authorization":"Bearer "+token,"Accept-Encoding":"identity"});
    for(const name of ["Accept","If-None-Match","If-Modified-Since"]){
      const value=request.headers.get(name);
      if(value&&value.length<=1024)headers.set(name,value);
    }
    const upstream=await fetch(target,{method:m,headers,redirect:"manual",cache:"no-store",signal:AbortSignal.timeout(25000)});
    if(upstream.status===401||upstream.status===403){memo=null;await upstream.body?.cancel();return output(503,"Origin unavailable");}
    if(upstream.status>=300&&upstream.status<400&&upstream.status!==304){await upstream.body?.cancel();return output(502,"Unexpected origin response");}
    const outgoing=new Headers();
    for(const name of RESPONSE_HEADERS){const value=upstream.headers.get(name);if(value!==null)outgoing.set(name,value);}
    outgoing.set("X-Content-Type-Options","nosniff");
    for(const [name,value] of Object.entries(EDGE_SECURITY))outgoing.set(name,value);
    // Keep dynamic responses fresh; only the application's immutable brand assets may cache.
    if(!u.pathname.startsWith("/assets/")||!upstream.ok)outgoing.set("Cache-Control","no-store");
    outgoing.set("X-Robots-Tag","noindex, nofollow"); // canary only; review before production
    return new Response(m==="HEAD"||upstream.status===304||upstream.status===204?null:upstream.body,{status:upstream.status,headers:outgoing});
  }catch{return output(503,"Origin unavailable");}
}};
