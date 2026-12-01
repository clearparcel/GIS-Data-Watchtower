import test from "node:test";
import assert from "node:assert/strict";
import {AUDIENCE,verifyReportToken,boundedJson} from "./report-auth.mjs";
import {report,ReportSlot} from "./report-worker.mjs";
const now=Date.parse("2026-01-01T08:00:30Z"),clock=()=>now,sec=now/1000;
const keys=await crypto.subtle.generateKey({name:"RSASSA-PKCS1-v1_5",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["sign","verify"]);
const jwk={...await crypto.subtle.exportKey("jwk",keys.publicKey),kid:"fixture-key",alg:"RS256",use:"sig"};
const encode=x=>Buffer.from(JSON.stringify(x)).toString("base64url");
const env={REPORT_SUB:"123456789012345678901",REPORT_EMAIL:["fixture","sample-project.iam.gserviceaccount.com"].join("@")};
const claims={iss:"https://accounts.google.com",aud:AUDIENCE,sub:env.REPORT_SUB,email:env.REPORT_EMAIL,email_verified:true,iat:sec,exp:sec+3600};
const fetcher=async(url)=>{assert.equal(url,"https://www.googleapis.com/oauth2/v3/certs");return Response.json({keys:[jwk]});};
async function signed(patch={},header={}){
 const input=encode({alg:"RS256",kid:jwk.kid,...header})+"."+encode({...claims,...patch});
 const signature=await crypto.subtle.sign("RSASSA-PKCS1-v1_5",keys.privateKey,new TextEncoder().encode(input));
 return input+"."+Buffer.from(signature).toString("base64url");
}
test("signature and exact audience, subject, verified email and freshness",async()=>{
 assert.equal(await verifyReportToken(await signed(),env,{clock,fetcher}),Math.floor(now/300000));
 for(const patch of [{aud:"wrong"},{sub:"999999999999"},{email:"wrong"},{email:undefined},{email_verified:false},{iss:"wrong"},{iat:sec-121},{iat:sec+31},{iat:sec-31},{exp:sec},{nbf:sec+31}]){
  await assert.rejects(verifyReportToken(await signed(patch),env,{clock,fetcher}));
 }
 await assert.rejects(verifyReportToken(await signed({}, {alg:"none"}),env,{clock,fetcher}));
 const token=await signed(),segments=token.split(".");segments[2]=(segments[2][0]==="A"?"B":"A")+segments[2].slice(1);
 await assert.rejects(verifyReportToken(segments.join("."),env,{clock,fetcher}));
});
test("bounded JSON deadline includes stalled body",async()=>{
 let cancelled=0;
 await assert.rejects(boundedJson("https://fixture.invalid",{},{ms:25,fetcher:async()=>new Response(new ReadableStream({cancel(){cancelled++;}}),{headers:{"Content-Type":"application/json"}})}));
 assert.equal(cancelled,1);
 await assert.rejects(boundedJson("https://fixture.invalid",{},{max:5,fetcher:async()=>Response.json({long:"fixture"})}));
});
test("bounded transport uses Workerd-compatible manual redirects and rejects every redirect",async()=>{
 for(const status of [300,301,302,303,304,305,307,308]){
  let calls=0,cancelled=0;
  const response=await boundedJson("https://fixture.invalid",{method:"GET",redirect:"follow"},{fetcher:async(url,opts)=>{
   calls++;assert.equal(url,"https://fixture.invalid");assert.equal(opts.redirect,"manual");
   return new Response(status===304?null:new ReadableStream({cancel(){cancelled++;}}),{status,headers:{Location:"https://other.invalid", "Content-Type":"application/json"}});
  }});
  assert.deepEqual(response,{status});assert.equal(calls,1);
  assert.equal(cancelled,status===304?0:1);
 }
 let calls=0;
 await assert.rejects(verifyReportToken(await signed(),env,{clock,fetcher:async(url,opts)=>{
  calls++;assert.equal(url,"https://www.googleapis.com/oauth2/v3/certs");assert.equal(opts.redirect,"manual");
  return Response.json({keys:[jwk]},{status:302,headers:{Location:"https://other.invalid"}});
 }}));
 assert.equal(calls,1);
});
test("one authenticated report; duplicate and denied calls never reach SQL",async()=>{
 let reserved=false,queries=0,attempts=0;
 const e={...env,REPORT_ACTIVE:"true",EDGE_DATASET:"fixture_edge",REFRESH_DATASET:"fixture_refresh",
 REPORT_LIMIT:{limit:async()=>({success:true})},REPORT_SLOT:{idFromName:x=>x,get:()=>({fetch:async()=>{attempts++;if(reserved)return new Response(null,{status:409});reserved=true;return new Response(null,{status:200});}})},
 ANALYTICS_SQL:{query:async()=>{queries++;return {rows:0,data:[]};}}};
 const req=async(patch={},path="/v1/report")=>new Request("https://fixture.invalid"+path,{method:"POST",headers:{authorization:"Bearer "+await signed(patch),"CF-Connecting-IP":"192.0.2.1"}});
 assert.equal((await report(await req({aud:"bad"}),e,{clock,fetcher})).status,401);
 assert.equal((await report(await req({},"/v1/report?sql=SELECT"),e,{clock,fetcher})).status,404);
 assert.equal((await report(await req(),{...e,REPORT_ACTIVE:"false"},{clock,fetcher})).status,503);
 assert.equal(attempts,0);assert.equal(queries,0);
 const r=await report(await req(),e,{clock,fetcher});
 assert.equal(r.status,200);const data=await r.json();assert.equal(data.scope,"staging");assert.equal(Object.keys(data.queries).length,4);
 assert.equal((await report(await req(),e,{clock,fetcher})).status,409);assert.equal(queries,4);
});
test("watermark rejects concurrent duplicate and future or old slots",async()=>{
 let prior,queue=Promise.resolve();
 const object=new ReportSlot({storage:{transaction(fn){const work=queue.then(()=>fn({get:async()=>prior,put:async(_,v)=>{prior=v;}}));queue=work.catch(()=>{});return work;}}});
 const current=Math.floor(Date.now()/300000);
 const call=slot=>object.fetch(new Request("https://internal.invalid/reserve",{method:"POST",headers:{"x-report-slot":String(slot)}}));
 assert.deepEqual((await Promise.all([call(current),call(current)])).map(r=>r.status).sort(),[200,409]);
 assert.equal((await call(current-1)).status,409);assert.equal((await call(current+1)).status,409);
});

test("wire-framed empty POST reaches authentication; ambiguous and nonempty framing fail closed",async()=>{
 const base="https://fixture.invalid/v1/report";
 const e={REPORT_ACTIVE:"true"};
 const req=(headers={},body)=>new Request(base,{method:"POST",headers,...(body===undefined?{}:{body,duplex:"half"})});
 const closed=()=>new ReadableStream({start(c){c.close();}});
 assert.equal((await report(req({"Content-Length":"0"},closed()),e)).status,401);
 assert.equal((await report(req({"Content-Length":"0"}),e)).status,401);
 assert.equal((await report(req({},closed()),e)).status,404);
 assert.equal((await report(req({"Content-Length":"1"}),e)).status,404);
 assert.equal((await report(req({"Transfer-Encoding":"chunked"}),e)).status,404);
 assert.equal((await report(req({"Content-Length":"0","Transfer-Encoding":"chunked"},closed()),e)).status,404);
 assert.equal((await report(req({"Content-Length":"0"},new Uint8Array([1])),e)).status,404);
 let cancelled=0;
 const stalled=new ReadableStream({cancel(){cancelled++;}});
 assert.equal((await report(req({"Content-Length":"0"},stalled),e)).status,404);
 assert.equal(cancelled,1);
});

test("authenticated wire-framed empty POST reaches exactly four queries; body bytes do not",async()=>{
 let queries=0,attempts=0,rates=0,certs=0;
 const e={...env,REPORT_ACTIVE:"true",EDGE_DATASET:"fixture_edge",REFRESH_DATASET:"fixture_refresh",
 REPORT_LIMIT:{limit:async()=>{rates++;return {success:true};}},REPORT_SLOT:{idFromName:x=>x,get:()=>({fetch:async()=>{attempts++;return new Response(null,{status:200});}})},
 ANALYTICS_SQL:{query:async()=>{queries++;return {rows:0,data:[]};}}};
 const auth="Bearer "+await signed();
 const headers={authorization:auth,"CF-Connecting-IP":"192.0.2.1","Content-Length":"0"};
 const request=body=>new Request("https://fixture.invalid/v1/report",{method:"POST",headers,body,duplex:"half"});
 const keyFetch=async(url)=>{certs++;return fetcher(url);};
 assert.equal((await report(request(new Uint8Array([1])),e,{clock,fetcher:keyFetch})).status,404);
 assert.deepEqual([rates,attempts,queries,certs],[0,0,0,0]);
 const r=await report(request(new ReadableStream({start(c){c.close();}})),e,{clock,fetcher:keyFetch});
 assert.equal(r.status,200);
 assert.equal(queries,4);assert.equal(attempts,1);assert.equal(rates,1);
});
