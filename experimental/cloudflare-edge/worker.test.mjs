import test from "node:test";
import assert from "node:assert/strict";
import {webcrypto} from "node:crypto";
import worker, {publicTarget,verifyGoogleToken,OriginIdentity,nextAdmission,originWeight,originLimits,identityMaxAge,refreshDiagnostic} from "./worker.mjs";
const admit=()=>new Request("https://relay.internal/admit",{method:"POST",headers:{"X-Origin-Weight":"1"}});
function memoryStorage(initial=[]){
 const stored=new Map(initial);let queue=Promise.resolve(),alarm=null;
 const storage={get:async k=>stored.get(k),put:async(k,v)=>stored.set(k,v),delete:async k=>stored.delete(k),setAlarm:async t=>{alarm=t;},
 transaction(fn){const result=queue.then(()=>fn(storage));queue=result.catch(()=>{});return result;}};
 return {storage,stored,alarm:()=>alarm};
}
if(!globalThis.crypto)globalThis.crypto=webcrypto;
const env={ORIGIN:"https://example-origin.run.app",INVOKER_SUB:"12345678901234567890",INVOKER_EMAIL:"test@example.invalid"};
const now=1800000000;
const {privateKey,publicKey}=await crypto.subtle.generateKey({name:"RSASSA-PKCS1-v1_5",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["sign","verify"]);
const jwk={...await crypto.subtle.exportKey("jwk",publicKey),kid:"fixture",alg:"RS256",use:"sig"};
const claims={iss:"https://accounts.google.com",aud:env.ORIGIN,sub:env.INVOKER_SUB,email:env.INVOKER_EMAIL,email_verified:true,iat:now-10,exp:now+3500};
const b64=x=>Buffer.from(x).toString("base64url");
async function jwt(overrides={},head={}){
 const unsigned=b64(JSON.stringify({alg:"RS256",kid:"fixture",...head}))+"."+b64(JSON.stringify({...claims,...overrides}));
 const sig=await crypto.subtle.sign("RSASSA-PKCS1-v1_5",privateKey,new TextEncoder().encode(unsigned));
 return unsigned+"."+b64(sig);
}
const fetcher=async (url,options)=>{
 assert.equal(url,"https://www.googleapis.com/oauth2/v3/certs");
 assert.equal(options.redirect,"manual");
 return Response.json({keys:[jwk]});
};
test("public route allowlist preserves real county and export query parameters",()=>{
 for(const path of ["/","/healthz","/api/state","/api/summary","/county?slug=cass","/source?id=mn-parcels","/api/county-profile?slug=cass&revision=abc123","/mngac?standard=parcel&view=county&county=cass","/snapshot.xlsx","/county-profile.pdf?slug=cass","/assets/watchtower-logo-123456abcdef.webp"])
 assert.equal(publicTarget("https://edge.example.invalid"+path,env),env.ORIGIN+(path==="/healthz"?"/api/health":path));
});
test("private paths, credential paths, repeated parameters and unexpected queries are rejected",()=>{
 for(const path of ["/private","/refresh","/__edge/refresh","/get","/api/admin","/api/health","/county?slug=a&slug=b","/county?url=https://example.invalid","/assets/not-approved.js","/api/state?secret=x"])
 assert.equal(publicTarget("https://edge.example.invalid"+path,env),null);
});
test("configured origin cannot contain userinfo or redirect target",()=>{
 for(const ORIGIN of ["https://example-origin.run.app@evil.invalid","http://example-origin.run.app","https://example-origin.run.app/path","https://evil.invalid"])
 assert.throws(()=>publicTarget("https://edge.example.invalid/",{...env,ORIGIN}));
});
test("Google signed identity verifies exact audience, subject and lifetime",async()=>{
 const t=await jwt();const r=await verifyGoogleToken(t,env,{now,fetcher});
 assert.equal(r.token,t);assert.equal(r.exp,claims.exp);
});
test("wrong issuer, audience, subject, email, expiry and future issuance rejected",async()=>{
 for(const c of [{iss:"https://evil.invalid"},{aud:"https://other.run.app"},{sub:"99999999999"},{email:"wrong@example.invalid"},{email_verified:false},{exp:now+60},{iat:now+600},{iat:now-900},{exp:now+99999}]){
   await assert.rejects(verifyGoogleToken(await jwt(c),env,{now,fetcher}));
 }
});
test("algorithm confusion, unknown key and tampered signature rejected",async()=>{
 await assert.rejects(verifyGoogleToken(await jwt({},{alg:"none"}),env,{now,fetcher}));
 await assert.rejects(verifyGoogleToken(await jwt({},{kid:"unknown"}),env,{now,fetcher}));
 const t=await jwt();const p=t.split(".");p[2]=b64(new Uint8Array(256));
 await assert.rejects(verifyGoogleToken(p.join("."),env,{now,fetcher}));
});
test("certificate service failure does not authorize",async()=>{
 await assert.rejects(verifyGoogleToken(await jwt(),env,{now,fetcher:async()=>new Response(null,{status:503})}));
});
test("Durable Object missing or nearly expired identity fails closed",async()=>{
 let record=null;
 const relay=new OriginIdentity({storage:{get:async()=>record,transaction:async fn=>fn({get:async()=>record})}},env);
 assert.equal((await relay.fetch(admit())).status,503);
 record={token:"test-token",aud:env.ORIGIN,sub:env.INVOKER_SUB,exp:Math.floor(Date.now()/1000)+30};
 assert.equal((await relay.fetch(admit())).status,503);
});
test("outer Worker rejects mutation, unknown routes, missing refresh identity and rate limit before origin",async()=>{
 const e={...env,PUBLIC_LIMIT:{limit:async()=>({success:false})},REFRESH_LIMIT:{limit:async()=>({success:false})}};
 const get=(path,method="GET",headers={})=>worker.fetch(new Request("https://edge.example.invalid"+path,{method,headers:{"CF-Connecting-IP":"192.0.2.1",...headers}}),e);
 assert.equal((await get("/","POST")).status,405);
 assert.equal((await get("/get")).status,404);
 assert.equal((await get("/__edge/refresh","POST")).status,401);
 assert.equal((await get("/")).status,429);
});
test("public request cannot return internal identity or caller authorization",async()=>{
 const old=globalThis.fetch;
 const stub={fetch:async (url,opts)=>{
 assert.equal(url,"https://relay.internal/admit");assert.equal(opts.method,"POST");assert.equal(opts.headers["X-Origin-Weight"],"2");
 return Response.json({token:"fixture-origin-identity",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:Math.floor(Date.now()/1000)-5,exp:Math.floor(Date.now()/1000)+1800});
 }};
 const e={...env,IDENTITY:{idFromName:()=>1,get:()=>stub},PUBLIC_LIMIT:{limit:async()=>({success:true})}};
 try{
 globalThis.fetch=async (url,opts)=>{
  assert.equal(url,env.ORIGIN+"/snapshot.csv");assert.equal(opts.headers.get("Authorization"),"Bearer fixture-origin-identity");
  assert.equal(opts.headers.get("Cookie"),null);assert.equal(opts.redirect,"manual");assert.equal(opts.cache,"no-store");
  return new Response("public CSV",{status:200,headers:{"Content-Type":"text/csv","Content-Disposition":"attachment; filename=fixture.csv","Set-Cookie":"private=1","Authorization":"never-forward","Content-Security-Policy":"default-src 'none'"}});
 };
 const r=await worker.fetch(new Request("https://edge.example.invalid/snapshot.csv",{headers:{"CF-Connecting-IP":"192.0.2.1","Authorization":"Bearer caller","Cookie":"secret=1"}}),e);
 assert.equal(r.status,200);assert.equal(await r.text(),"public CSV");
 assert.equal(r.headers.get("Set-Cookie"),null);assert.equal(r.headers.get("Authorization"),null);
 assert.equal(r.headers.get("Content-Security-Policy"),"default-src 'none'");
 assert.equal(r.headers.get("Strict-Transport-Security"),"max-age=31536000; includeSubDomains");
 assert.equal(r.headers.get("Permissions-Policy"),"geolocation=(), camera=(), microphone=()");
 }finally{globalThis.fetch=old;}
});

test("JWKS rejects redirects even if they have a valid key body",async()=>{
 const t=await jwt();
 for(const status of [301,302,307,308]){
  await assert.rejects(verifyGoogleToken(t,env,{now,fetcher:async(url,options)=>{
   assert.equal(options.redirect,"manual");
   return new Response(JSON.stringify({keys:[jwk]}),{status,headers:{Location:"https://example.invalid/keys"}});
  }}),/key_service_unavailable/);
 }
});
test("malformed JWKS documents fail closed",async()=>{
 const t=await jwt();
 for(const data of [null,{}, {keys:"not-array"}]) await assert.rejects(verifyGoogleToken(t,env,{now,fetcher:async()=>Response.json(data)}),/key_response_invalid/);
});

test("rotation rejects an older or competing same-time signed identity and alarm expires stored identity",async()=>{
 const oldFetch=globalThis.fetch;
 const stored=new Map();
 let alarm=null;
 const storage={
   get:async k=>stored.get(k),
   put:async(k,v)=>stored.set(k,v),
   delete:async k=>stored.delete(k),
   setAlarm:async t=>{alarm=t;},
   transaction:async fn=>fn(storage)
 };
 const current=Math.floor(Date.now()/1000);
 const make=async iat=>jwt({iat,exp:iat+3600});
 const newer=await make(current-5),older=await make(current-25);
 const conflicting=await jwt({iat:current-5,exp:current-5+3500});
 const relay=new OriginIdentity({storage},env);
 const rotate=t=>relay.fetch(new Request("https://relay.internal/rotate",{method:"POST",headers:{Authorization:"Bearer "+t}}));
 try{
   globalThis.fetch=fetcher;
   assert.equal((await rotate(newer)).status,204);
   assert.equal((await rotate(newer)).status,204);
   assert.equal((await rotate(older)).status,409);
   assert.equal((await rotate(conflicting)).status,409);
   assert.equal(stored.get("origin-identity").token,newer);
   assert.equal(alarm,(current-5+3600-120)*1000);
   const latest=await make(current-1);
   assert.equal((await rotate(latest)).status,204);
   assert.equal(stored.get("origin-identity").token,latest);
   await relay.alarm();
   assert.equal(stored.has("origin-identity"),true);
   stored.get("origin-identity").exp=current-1;
   await relay.alarm();
   assert.equal(stored.has("origin-identity"),false);
   assert.equal((await relay.fetch(admit())).status,503);
 }finally{globalThis.fetch=oldFetch;}
});


test("stored identity cannot be reused after the configured audience or subject changes",async()=>{
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:Math.floor(Date.now()/1000)-5,exp:Math.floor(Date.now()/1000)+1800};
 for(const e of [{...env,ORIGIN:"https://other-origin.run.app"},{...env,INVOKER_SUB:"99999999999999999999"}]){
  const relay=new OriginIdentity({storage:{get:async()=>record,transaction:async fn=>fn({get:async()=>record})}},e);
  assert.equal((await relay.fetch(admit())).status,503);
 }
});
test("invalid refresh claims are rejected before reaching the shared object",async()=>{
 const e={...env,REFRESH_LIMIT:{limit:async()=>({success:true})},IDENTITY:{idFromName:()=>{throw Error("unexpected shared object access");}}};
 const t=await jwt({iat:Math.floor(Date.now()/1000)-10,exp:Math.floor(Date.now()/1000)+3500,aud:"https://other-origin.run.app"});
 const r=await worker.fetch(new Request("https://edge.example.invalid/__edge/refresh",{method:"POST",headers:{"CF-Connecting-IP":"192.0.2.1",Authorization:"Bearer "+t}}),e);
 assert.equal(r.status,401);
});


test("bounded tracking parameters are discarded and never forwarded to Cloud Run",()=>{
 assert.equal(publicTarget("https://edge.example.invalid/?utm_source=chatgpt.com",env),env.ORIGIN+"/");
 assert.equal(publicTarget("https://edge.example.invalid/county?utm_source=chatgpt.com&slug=cass&utm_medium=referral",env),env.ORIGIN+"/county?slug=cass");
 assert.equal(publicTarget("https://edge.example.invalid/county?slug=cass&utm_source=a&utm_source=b",env),null);
 assert.equal(publicTarget("https://edge.example.invalid/county?slug=cass&utm_source=a&url=https://example.invalid",env),null);
 assert.equal(publicTarget("https://edge.example.invalid/?utm_source=%00",env),null);
 assert.equal(publicTarget("https://edge.example.invalid/?utm_source="+"a".repeat(257),env),null);
 assert.equal(publicTarget("https://edge.example.invalid/__edge/refresh?utm_source=a",env),null);
});


test("weighted UTC windows reject excess, retain day totals and roll over",()=>{
 const t=86400+30,limits={minute:10,day:12};
 const a=nextAdmission(undefined,8,limits,t);
 assert.equal(a.allowed,true);
 assert.equal(nextAdmission(a.next,4,limits,t).allowed,false);
 const b=nextAdmission(a.next,4,limits,t+60);
 assert.equal(b.allowed,true);assert.equal(b.next.dayUnits,12);
 assert.equal(nextAdmission(b.next,1,limits,t+120).retry,86400-150);
 assert.equal(nextAdmission(b.next,8,limits,2*86400).next.dayUnits,8);
 assert.throws(()=>nextAdmission(b.next,1,limits,t),/invalid_budget_state/);
 assert.throws(()=>nextAdmission({minute:0,day:0,minuteUnits:2,dayUnits:1},1,limits,t),/invalid_budget_state/);
 assert.equal(originWeight("/county-profile.pdf"),8);
 assert.equal(originWeight("/snapshot.xlsx"),8);
 assert.equal(originWeight("/api/state"),4);
 assert.equal(originWeight("/parcel-sources.csv"),2);
 assert.equal(originWeight("/"),1);
});

test("shared admission admits at most the persisted minute budget and survives object recreation",async()=>{
 const t=Math.floor(Date.now()/1000), minute=Math.floor(t/60),day=Math.floor(t/86400);
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-5,exp:t+1800};
 const f=memoryStorage([["origin-identity",record],["origin-admission-v1",{minute,day,minuteUnits:592,dayUnits:592}]]);
 const r=new OriginIdentity({storage:f.storage},env);
 const results=await Promise.all(Array.from({length:16},()=>r.fetch(admit())));
 assert.equal(results.filter(x=>x.status===200).length,8);
 assert.equal(results.filter(x=>x.status===429).length,8);
 const again=new OriginIdentity({storage:f.storage},env);
 assert.equal((await again.fetch(admit())).status,429);
 assert.equal(f.stored.get("origin-admission-v1").minuteUnits,600);
 assert.equal((await again.fetch(new Request("https://relay.internal/get"))).status,404);
 assert.equal((await again.fetch(new Request("https://relay.internal/admit",{method:"POST",headers:{"X-Origin-Weight":"0"}}))).status,400);
});

test("every public origin call requires admission; rejection or storage failure cannot reach origin",async()=>{
 const old=globalThis.fetch;let calls=0,originCalls=0,mode=200;
 const stub={fetch:async(url,opts)=>{
  calls++;assert.equal(url,"https://relay.internal/admit");
  if(mode===429)return new Response(null,{status:429,headers:{"Retry-After":"42"}});
  if(mode===503)throw Error("fixture storage error");
  return Response.json({token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:Math.floor(Date.now()/1000)-5,exp:Math.floor(Date.now()/1000)+1800});
 }};
 const e={...env,IDENTITY:{idFromName:()=>1,get:()=>stub},PUBLIC_LIMIT:{limit:async()=>({success:true})}};
 const request=()=>new Request("https://edge.example.invalid/",{headers:{"CF-Connecting-IP":"192.0.2.1"}});
 try{
  globalThis.fetch=async()=>{originCalls++;return new Response("fixture");};
  for(let i=0;i<2;i++)assert.equal((await worker.fetch(request(),e)).status,200);
  mode=429;const denied=await worker.fetch(request(),e);assert.equal(denied.status,429);assert.equal(denied.headers.get("Retry-After"),"42");
  mode=503;assert.equal((await worker.fetch(request(),e)).status,503);
  assert.equal(calls,4);assert.equal(originCalls,2);
 }finally{globalThis.fetch=old;}
});

test("separate persisted refresh budget rejects excess before key lookup",async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000);
 const minute=Math.floor(t/60),day=Math.floor(t/86400);
 const f=memoryStorage([["refresh-admission-v1",{minute,day,minuteUnits:6,dayUnits:6}]]);
 const r=new OriginIdentity({storage:f.storage},env);
 const token=await jwt({iat:t-5,exp:t+3500});
 try{
  globalThis.fetch=async()=>{throw Error("unexpected key retrieval");};
  const result=await r.fetch(new Request("https://relay.internal/rotate",{method:"POST",headers:{Authorization:"Bearer "+token}}));
  assert.equal(result.status,429);
  assert.equal(f.stored.get("refresh-admission-v1").minuteUnits,6);
  assert.equal(f.stored.has("origin-admission-v1"),false);
 }finally{globalThis.fetch=old;}
});

test("forged plausible refresh claims never reach shared object",async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000);
 const token=await jwt({iat:t-5,exp:t+3500});const parts=token.split(".");
 parts[2]=b64(new Uint8Array(256));
 let contacted=false;
 const e={...env,REFRESH_LIMIT:{limit:async()=>({success:true})},IDENTITY:{idFromName:()=>{contacted=true;throw Error("unexpected shared object");}}};
 try{
  globalThis.fetch=fetcher;
  const result=await worker.fetch(new Request("https://edge.example.invalid/__edge/refresh",{method:"POST",headers:{"CF-Connecting-IP":"192.0.2.1",Authorization:"Bearer "+parts.join(".")}}),e);
  assert.equal(result.status,401);assert.equal(contacted,false);
 }finally{globalThis.fetch=old;}
});

test("signing key cache is bounded and does not refresh per unknown key",async()=>{
 let calls=0;const keys=async()=>{calls++;return Response.json({keys:[jwk]});};
 const fresh=await jwt();
 await verifyGoogleToken(fresh,env,{now,fetcher:keys,useCache:true});
 await verifyGoogleToken(fresh,env,{now:now+10,fetcher:keys,useCache:true});
 await assert.rejects(verifyGoogleToken(await jwt({},{kid:"other"}),env,{now:now+20,fetcher:keys,useCache:true}),/unknown_key/);
 assert.equal(calls,1);
 await verifyGoogleToken(fresh,env,{now:now+301,fetcher:keys,useCache:true});
 assert.equal(calls,2);
});


test("canary ceilings can only be reduced and malformed limits fail closed",()=>{
 assert.deepEqual(originLimits(env),{minute:600,day:40000});
 assert.deepEqual(originLimits({...env,ORIGIN_MINUTE_UNITS:"12",ORIGIN_DAY_UNITS:"400"}),{minute:12,day:400});
 for(const values of [{ORIGIN_MINUTE_UNITS:"601"},{ORIGIN_DAY_UNITS:"40001"},{ORIGIN_MINUTE_UNITS:"0"},{ORIGIN_MINUTE_UNITS:"12.5"},{ORIGIN_MINUTE_UNITS:"20",ORIGIN_DAY_UNITS:"10"}])assert.throws(()=>originLimits({...env,...values}),/invalid_budget_config/);
});


test("shortened identity age is bounded and cannot extend Google expiry",async()=>{
 const e={...env,ORIGIN_IDENTITY_MAX_AGE_SECONDS:"90"};
 assert.equal(identityMaxAge(env),3600);assert.equal(identityMaxAge(e),90);
 for(const raw of ["0","29","3601","1e3","30.5"," 90"])assert.throws(()=>identityMaxAge({...env,ORIGIN_IDENTITY_MAX_AGE_SECONDS:raw}),/invalid_identity_age/);
 await assert.rejects(verifyGoogleToken(await jwt({iat:now-90,exp:now+3500}),e,{now,fetcher}),/invalid_time/);
 const t=await jwt({iat:now-89,exp:now+3500});assert.equal((await verifyGoogleToken(t,e,{now,fetcher})).token,t);
 const current=Math.floor(Date.now()/1000);
 const f=memoryStorage([["origin-identity",{token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:current-90,exp:current+3500}]]);
 const relay=new OriginIdentity({storage:f.storage},e);
 assert.equal((await relay.fetch(admit())).status,503);await relay.alarm();assert.equal(f.stored.has("origin-identity"),false);
});

test("shortened credential expiry never spends admission and fresh signed rotation restores service",async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000);
 const e={...env,ORIGIN_IDENTITY_MAX_AGE_SECONDS:"90"};
 const f=memoryStorage([["origin-identity",{token:"stale",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-100,exp:t+3400}]]);
 const relay=new OriginIdentity({storage:f.storage},e);
 const rotate=async iat=>relay.fetch(new Request("https://relay.internal/rotate",{method:"POST",headers:{Authorization:"Bearer "+await jwt({iat,exp:iat+3600})}}));
 try{
  globalThis.fetch=fetcher;
  assert.equal((await relay.fetch(admit())).status,503);assert.equal(f.stored.has("origin-admission-v1"),false);
  assert.equal((await rotate(t-100)).status,401);
  assert.equal((await rotate(t-5)).status,204);assert.equal(f.alarm(),(t+85)*1000);
  assert.equal((await relay.fetch(admit())).status,200);await relay.alarm();assert.equal(f.stored.has("origin-identity"),true);
 }finally{globalThis.fetch=old;}
});


test("expired newer credential leaves a watermark that blocks a still-valid older token",async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000);
 const f=memoryStorage();const relay=new OriginIdentity({storage:f.storage},env);
 const newer=await jwt({iat:t-5,exp:t+160}),older=await jwt({iat:t-30,exp:t+3500});
 const rotate=token=>relay.fetch(new Request("https://relay.internal/rotate",{method:"POST",headers:{Authorization:"Bearer "+token}}));
 try{
  globalThis.fetch=fetcher;
  assert.equal((await rotate(newer)).status,204);
  f.stored.get("origin-identity").exp=t-1;await relay.alarm();
  assert.equal(f.stored.has("origin-identity"),false);
  const watermark=f.stored.get("origin-rotation-watermark-v1");assert.equal(watermark.iat,t-5);assert.match(watermark.fingerprint,/^[0-9a-f]{64}$/);assert.equal("token" in watermark,false);
  assert.equal((await rotate(older)).status,409);assert.equal((await rotate(newer)).status,409);
  assert.equal(f.stored.has("origin-identity"),false);
  assert.equal((await rotate(await jwt({iat:t-1,exp:t+3500}))).status,204);
  assert.equal((await relay.fetch(admit())).status,200);
 }finally{globalThis.fetch=old;}
});

test("identical verified token retries have a separate allowance and cannot starve new rotation",async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000);
 const f=memoryStorage();const relay=new OriginIdentity({storage:f.storage},env);
 const token=await jwt({iat:t-5,exp:t+3500});
 const rotate=token=>relay.fetch(new Request("https://relay.internal/rotate",{method:"POST",headers:{Authorization:"Bearer "+token}}));
 try{
  globalThis.fetch=fetcher;
  assert.equal((await rotate(token)).status,204);
  const firstAlarm=f.alarm();
  for(let i=0;i<12;i++)assert.equal((await rotate(token)).status,204);
  assert.equal((await rotate(token)).status,429);
  assert.equal(f.stored.get("refresh-admission-v1").dayUnits,1);
  assert.equal(f.stored.get("refresh-replay-v1").dayUnits,12);assert.equal(f.alarm(),firstAlarm);
  assert.equal((await rotate(await jwt({iat:t-1,exp:t+3500}))).status,204);
  assert.equal(f.stored.get("refresh-admission-v1").dayUnits,2);
 }finally{globalThis.fetch=old;}
});


test("refresh diagnostics emit only allowlisted stage and reason labels",()=>{
 const points=[],e={...env,REFRESH_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)}};
 refreshDiagnostic(e,"edge_signature","fixture-do-not-record");
 refreshDiagnostic(e,"fixture-invalid-stage","accepted");
 refreshDiagnostic(e,"object_rotation","accepted");
 assert.deepEqual(points,[
  {indexes:["refresh-v1"],blobs:["edge_signature","internal_error"],doubles:[1]},
  {indexes:["refresh-v1"],blobs:["object_rotation","accepted"],doubles:[1]}
 ]);
 assert.doesNotThrow(()=>refreshDiagnostic({...env,REFRESH_DIAGNOSTICS:{writeDataPoint(){throw Error("fixture")}}},"edge_result","accepted"));
});


test("older signed token is admitted only as an exact previously accepted live retry",async()=>{
 const oldFetch=globalThis.fetch,oldNow=Date.now,t=Math.floor(Date.now()/1000),points=[];
 const e={...env,REFRESH_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)},REFRESH_LIMIT:{limit:async()=>({success:true})}};
 const f=memoryStorage(),relay=new OriginIdentity({storage:f.storage},e);
 let contacts=0;
 e.IDENTITY={idFromName:()=>1,get:()=>({fetch:(url,opts)=>{contacts++;return relay.fetch(new Request(url,opts));}})};
 const send=token=>worker.fetch(new Request("https://edge.example.invalid/__edge/refresh",{method:"POST",headers:{"CF-Connecting-IP":"192.0.2.1",Authorization:"Bearer "+token}}),e);
 const token=await jwt({iat:t-5,exp:t+3500});
 try{
  globalThis.fetch=fetcher;
  Date.now=()=>t*1000;
  assert.equal((await send(token)).status,204);
  const initial=structuredClone(f.stored.get("origin-identity")),stamp=structuredClone(f.stored.get("origin-rotation-watermark-v1")),alarm=f.alarm();
  Date.now=()=>(t+1200)*1000;
  assert.equal((await send(token)).status,204);
  assert.deepEqual(f.stored.get("origin-identity"),initial);
  assert.deepEqual(f.stored.get("origin-rotation-watermark-v1"),stamp);
  assert.equal(f.alarm(),alarm);
  assert.equal(f.stored.get("refresh-admission-v1").dayUnits,1);
  assert.equal(f.stored.get("refresh-replay-v1").dayUnits,1);
  assert.ok(points.some(p=>p.blobs[0]==="object_rotation"&&p.blobs[1]==="duplicate"));
  const count=contacts,forged=token.split(".");forged[2]=b64(new Uint8Array(256));
  assert.equal((await send(forged.join("."))).status,401);
  assert.equal(contacts,count);
  const competing=await jwt({iat:t-5,exp:t+3499});
  assert.equal((await send(competing)).status,409);
  const unseenOlder=await jwt({iat:t-10,exp:t+3500});
  assert.equal((await send(unseenOlder)).status,409);
  const unseenNewer=await jwt({iat:t+10,exp:t+3500});
  assert.equal((await send(unseenNewer)).status,401);
  assert.ok(points.some(p=>p.blobs[0]==="object_rotation"&&p.blobs[1]==="issuance_too_old"));
  assert.deepEqual(f.stored.get("origin-identity"),initial);assert.equal(f.alarm(),alarm);
  Date.now=()=>(t+3380)*1000;
  assert.equal((await send(token)).status,401); // original 120-second margin
  await relay.alarm();
  assert.equal(f.stored.has("origin-identity"),false);
  assert.deepEqual(f.stored.get("origin-rotation-watermark-v1"),stamp);
 }finally{globalThis.fetch=oldFetch;Date.now=oldNow;}
});

test("otherwise valid unseen older token cannot bootstrap an empty identity object",async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000),points=[];
 const token=await jwt({iat:t-601,exp:t+2900});
 const e={...env,REFRESH_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)},REFRESH_LIMIT:{limit:async()=>({success:true})}};
 const f=memoryStorage(),relay=new OriginIdentity({storage:f.storage},e);
 e.IDENTITY={idFromName:()=>1,get:()=>({fetch:(url,opts)=>relay.fetch(new Request(url,opts))})};
 try{
  globalThis.fetch=fetcher;
  const result=await worker.fetch(new Request("https://edge.example.invalid/__edge/refresh",{method:"POST",headers:{"CF-Connecting-IP":"192.0.2.1",Authorization:"Bearer "+token}}),e);
  assert.equal(result.status,401);
  assert.equal(f.stored.has("origin-identity"),false);
  assert.equal(f.stored.has("refresh-admission-v1"),false);
  assert.ok(points.some(p=>p.blobs[0]==="object_rotation"&&p.blobs[1]==="issuance_too_old"));
  await assert.rejects(verifyGoogleToken(token,env,{now:t,fetcher}),/invalid_time/);
 }finally{globalThis.fetch=old;}
});


test("admission telemetry reports only committed weighted counters and UTC buckets",async()=>{
 const oldNow=Date.now,t=1800000030,minute=Math.floor(t/60),day=Math.floor(t/86400),points=[];
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-5,exp:t+1800};
 const e={...env,ORIGIN_MINUTE_UNITS:"8",ORIGIN_DAY_UNITS:"10",EDGE_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)}};
 const f=memoryStorage([["origin-identity",record]]);
 const relay=new OriginIdentity({storage:f.storage},e);
 try{
  Date.now=()=>t*1000;
  const weighted=new Request("https://relay.internal/admit",{method:"POST",headers:{"X-Origin-Weight":"8"}});
  assert.equal((await relay.fetch(weighted)).status,200);
  assert.equal((await relay.fetch(admit())).status,429);
  assert.deepEqual(points,[{indexes:["admission-v1"],blobs:["reserved"],doubles:[8,8,8,minute,day]}]);
  Date.now=()=>(t+60)*1000;
  assert.equal((await relay.fetch(admit())).status,200);
  assert.deepEqual(points[1],{indexes:["admission-v1"],blobs:["reserved"],doubles:[1,1,9,minute+1,day]});
  f.stored.delete("origin-identity");
  assert.equal((await relay.fetch(admit())).status,503);
  assert.equal(points.length,2);
 }finally{Date.now=oldNow;}
});

test("admission telemetry does not run on transaction failure and cannot change committed admission",async()=>{
 const t=Math.floor(Date.now()/1000),points=[];
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-5,exp:t+1800};
 const f=memoryStorage([["origin-identity",record]]);
 const e={...env,EDGE_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)}};
 const broken=new OriginIdentity({storage:{transaction:async fn=>{
  await fn({get:async key=>key==="origin-identity"?record:undefined,put:async()=>{}});
  throw Error("fixture commit failure");
 }}},e);
 await assert.rejects(broken.fetch(admit()),/fixture commit failure/);
 assert.equal(points.length,0);
 const relay=new OriginIdentity({storage:f.storage},{...env,EDGE_DIAGNOSTICS:{writeDataPoint(){throw Error("fixture sink failure");}}});
 assert.equal((await relay.fetch(admit())).status,200);
 assert.equal(f.stored.get("origin-admission-v1").dayUnits,1);
});


test("public result telemetry distinguishes bounded admission outcomes and samples pre-admission rejections",async()=>{
 const oldFetch=globalThis.fetch,oldRandom=Math.random,t=Math.floor(Date.now()/1000),points=[];
 let allowed=true,mode="admitted",status=200,contacts=0;
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-5,exp:t+1800};
 const e={...env,EDGE_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)},
  PUBLIC_LIMIT:{limit:async()=>({success:allowed})},
  IDENTITY:{idFromName:()=>1,get:()=>({fetch:async()=>{
   if(mode==="limited")return new Response(null,{status:429,headers:{"Retry-After":"60"}});
   if(mode==="unavailable")return new Response(null,{status:503});
   return Response.json(record);
  }})}};
 const send=(path="/county?slug=fixture-county",method="GET")=>worker.fetch(new Request("https://edge.example.invalid"+path,{method,headers:{"CF-Connecting-IP":"192.0.2.1"}}),e);
 const expectPoint=(reason,multiplier)=>assert.deepEqual(points.at(-1),{indexes:["public-result-v1"],blobs:[reason],doubles:[multiplier]});
 try{
  Math.random=()=>0;
  globalThis.fetch=async()=>{contacts++;if(status===0)throw Error("fixture-error");return new Response(null,{status});};
  assert.equal((await send("/private")).status,404);
  assert.equal((await send("/","POST")).status,405);
  assert.equal(points.length,0);assert.equal(contacts,0);
  allowed=false;
  assert.equal((await send()).status,429);expectPoint("ip_limited",32);
  Math.random=()=>0.99;
  assert.equal((await send()).status,429);assert.equal(points.length,1);
  Math.random=()=>0;allowed=true;mode="limited";
  assert.equal((await send()).status,429);expectPoint("global_limited",32);
  mode="unavailable";
  assert.equal((await send()).status,503);expectPoint("admission_unavailable",32);
  assert.equal(contacts,0);
  mode="admitted";Math.random=()=>0.99;
  for(const [upstream,edge,reason] of [[200,200,"upstream_2xx"],[204,204,"upstream_2xx"],
    [304,304,"upstream_304"],[401,503,"origin_auth_denied"],[403,503,"origin_auth_denied"],
    [302,502,"origin_redirect"],[404,404,"upstream_4xx"],[429,429,"upstream_4xx"],
    [500,500,"upstream_5xx"],[0,503,"origin_unavailable"]]){
   status=upstream;assert.equal((await send()).status,edge);expectPoint(reason,1);
  }
  assert.equal(points.length,13);
  for(const value of ["fixture-county","fixture-error","192.0.2.1","edge.example.invalid"])assert.equal(JSON.stringify(points).includes(value),false);
  e.EDGE_DIAGNOSTICS={writeDataPoint(){throw Error("fixture sink failure");}};
  status=200;assert.equal((await send()).status,200);
  delete e.EDGE_DIAGNOSTICS;assert.equal((await send()).status,200);
 }finally{globalThis.fetch=oldFetch;Math.random=oldRandom;}
});


test("hashed assets preserve immutable cache headers on revalidation", async () => {
  const originalFetch = globalThis.fetch;
  const issuedAt = Math.floor(Date.now() / 1000);
  const record = {token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:issuedAt,exp:issuedAt+1800};
  const fixture = {
    ...env,
    PUBLIC_LIMIT:{limit:async()=>({success:true})},
    IDENTITY:{idFromName:()=>1,get:()=>({fetch:async()=>Response.json(record)})},
  };
  const asset = "/assets/watchtower-logo-123456abcdef.webp";
  const immutable = "public, max-age=31536000, immutable";
  const etag = '"123456abcdef"';
  try {
    for (const [path,status,expected] of [
      [asset,200,immutable],
      [asset,304,immutable],
      [asset,404,"no-store"],
      ["/api/summary",304,"no-store"],
    ]) {
      globalThis.fetch = async (url,options) => {
        assert.equal(url,env.ORIGIN+path);
        assert.equal(options.headers.get("If-None-Match"),etag);
        return new Response(status===304?null:"fixture",{
          status,headers:{"Cache-Control":immutable,"ETag":etag},
        });
      };
      const response = await worker.fetch(new Request("https://edge.example.invalid"+path,{
        headers:{"CF-Connecting-IP":"192.0.2.1","If-None-Match":etag},
      }),fixture);
      assert.equal(response.status,status);
      assert.equal(response.headers.get("ETag"),etag);
      assert.equal(response.headers.get("Cache-Control"),expected,path+" "+status);
      if (status===304) assert.equal(response.body,null);
      else await response.body.cancel();
    }
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("simultaneous identical verified refreshes count only one new rotation", {timeout:3000},async()=>{
 const old=globalThis.fetch,t=Math.floor(Date.now()/1000),points=[];
 const token=await jwt({iat:t-5,exp:t+3500});
 const e={...env,REFRESH_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)}};
 const f=memoryStorage(),relay=new OriginIdentity({storage:f.storage},e);
 let arrivals=0,release;
 const barrier=new Promise(resolve=>{release=resolve;});
 const rotate=()=>relay.fetch(new Request("https://relay.internal/rotate",{method:"POST",headers:{Authorization:"Bearer "+token}}));
 try{
  globalThis.fetch=async()=>{if(++arrivals===2)release();await barrier;return Response.json({keys:[jwk]});};
  const results=await Promise.all([rotate(),rotate()]);
  assert.deepEqual(results.map(r=>r.status),[204,204]);
  assert.equal(arrivals,2);
  const outcomes=points.filter(p=>p.blobs[0]==="object_rotation").map(p=>p.blobs[1]).sort();
  assert.deepEqual(outcomes,["accepted","duplicate"]);
  assert.equal(f.stored.get("origin-identity").token,token);
  assert.equal(f.alarm(),(t+3500-120)*1000);
 }finally{globalThis.fetch=old;}
});


test("committed telemetry counters reset on UTC midnight and emit once on transaction retry",async()=>{
 const oldNow=Date.now,day=21000,t=(day+1)*86400-1,points=[];
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-5,exp:t+1800};
 const e={...env,ORIGIN_MINUTE_UNITS:"8",ORIGIN_DAY_UNITS:"10",EDGE_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)}};
 const stored=new Map([["origin-identity",record]]);
 let callbacks=0;
 const storage={transaction:async fn=>{
  const makeTx=()=>{
   const draft=new Map(stored);
   return {draft,tx:{get:async key=>draft.get(key),put:async(key,value)=>draft.set(key,value)}};
  };
  const discarded=makeTx();callbacks++;
  await fn(discarded.tx);
  const committed=makeTx();callbacks++;
  const result=await fn(committed.tx);
  for(const [key,value] of committed.draft)stored.set(key,value);
  return result;
 }};
 const relay=new OriginIdentity({storage},e);
 const weighted=new Request("https://relay.internal/admit",{method:"POST",headers:{"X-Origin-Weight":"8"}});
 try{
  Date.now=()=>t*1000;
  assert.equal((await relay.fetch(weighted)).status,200);
  assert.deepEqual(points,[{indexes:["admission-v1"],blobs:["reserved"],doubles:[8,8,8,(day+1)*1440-1,day]}]);
  Date.now=()=>(t+1)*1000;
  assert.equal((await relay.fetch(admit())).status,200);
  assert.deepEqual(points[1],{indexes:["admission-v1"],blobs:["reserved"],doubles:[1,1,1,(day+1)*1440,day+1]});
  assert.equal(points.length,2);
  assert.equal(callbacks,4);
  assert.equal(stored.get("origin-admission-v1").dayUnits,1);
 }finally{Date.now=oldNow;}
});

test("committed admission followed by internal response failure stays counted without an origin fetch",async()=>{
 const oldRandom=Math.random,oldFetch=globalThis.fetch,t=Math.floor(Date.now()/1000),points=[];
 const record={token:"fixture",aud:env.ORIGIN,sub:env.INVOKER_SUB,iat:t-5,exp:t+1800};
 const e={...env,EDGE_DIAGNOSTICS:{writeDataPoint:p=>points.push(p)},
  PUBLIC_LIMIT:{limit:async()=>({success:true})}};
 const f=memoryStorage([["origin-identity",record]]);
 const relay=new OriginIdentity({storage:f.storage},e);
 e.IDENTITY={idFromName:()=>1,get:()=>({fetch:async(url,opts)=>{
   const reserved=await relay.fetch(new Request(url,opts));
   assert.equal(reserved.status,200);
   throw Error("fixture transport failure after commit");
 }})};
 let originCalls=0;
 try{
  Math.random=()=>0;
  globalThis.fetch=async()=>{originCalls++;return new Response(null,{status:200});};
  const response=await worker.fetch(new Request("https://edge.example.invalid/healthz",{headers:{"CF-Connecting-IP":"192.0.2.1"}}),e);
  assert.equal(response.status,503);
  assert.equal(originCalls,0);
  assert.equal(f.stored.get("origin-admission-v1").dayUnits,1);
  assert.equal(points.length,2);
  assert.equal(points[0].indexes[0],"admission-v1");
  assert.deepEqual(points[1],{indexes:["public-result-v1"],blobs:["admission_unavailable"],doubles:[32]});
 }finally{Math.random=oldRandom;globalThis.fetch=oldFetch;}
});
