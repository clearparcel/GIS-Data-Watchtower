import test from "node:test";
import assert from "node:assert/strict";
import {config,createHandler,runtimeToken} from "./report-server.mjs";
const now=Date.parse("2026-01-01T08:00:30Z");
const job="projects/sample-project/locations/us-central1/jobs/fixture-collector";
const scope={active:true,schedulerJob:job,write:true};
const headers={"x-cloudscheduler-jobname":job,"x-cloudscheduler-scheduletime":"2026-01-01T08:00:00Z","content-length":"0"};
const invoke=(handler,patch={})=>new Promise(resolve=>handler({method:"POST",url:"/v1/collect",headers,...patch},{writeHead(status){this.status=status;},end(body){resolve({status:this.status,body:JSON.parse(body)});}}));
test("handler refuses wrong route, wrong schedule, unexpected body and same-slot duplicate",async()=>{
 let runs=0;
 const handler=createHandler(scope,{clock:()=>now,run:async()=>{runs++;return {status:"sample",reportStatus:"accepted",write:{heartbeat:{status:"accepted"}}};}});
 assert.equal((await invoke(handler,{url:"/"})).status,404);
 assert.equal((await invoke(handler,{headers:{...headers,"content-length":"5"}})).status,404);
 assert.equal((await invoke(handler,{headers:{...headers,"x-cloudscheduler-jobname":"wrong"}})).status,400);
 assert.equal((await invoke(handler,{headers:{...headers,"x-cloudscheduler-scheduletime":"2026-01-01T07:55:00Z"}})).status,400);
 assert.equal(runs,0);
 assert.deepEqual(await invoke(handler),{status:200,body:{status:"sample",reportStatus:"accepted",metricConfirmed:true}});
 assert.equal((await invoke(handler)).status,409);
 assert.equal(runs,1);
});
test("inactive and uncertain metric handoff do not produce success claims",async()=>{
 const off=createHandler({active:false},{run:()=>{throw Error("must not run");}});
 assert.deepEqual(await invoke(off),{status:200,body:{status:"disabled"}});
 const h=createHandler(scope,{clock:()=>now,run:async()=>({status:"sample",reportStatus:"accepted",write:{heartbeat:{status:"not_confirmed"}}})});
 assert.equal((await invoke(h)).status,503);
});
test("metadata token fetch uses fixed Google runtime address and no redirect",async()=>{
 const token=await runtimeToken(async(url,opts)=>{
  assert.equal(url,"http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token");
  assert.equal(opts.headers["Metadata-Flavor"],"Google");assert.equal(opts.redirect,"manual");
  return Response.json({access_token:"fixture-access",token_type:"Bearer",expires_in:3600});
 });
 assert.equal(token,"fixture-access");
 await assert.rejects(runtimeToken(async()=>Response.json({access_token:"fixture-access",token_type:"Bearer",expires_in:1})));
 let redirects=0;
 await assert.rejects(runtimeToken(async(url,opts)=>{
  redirects++;assert.equal(opts.redirect,"manual");
  return new Response(null,{status:307,headers:{Location:"https://other.invalid"}});
 }));
 assert.equal(redirects,1);
});
test("configuration defaults closed and requires staging and explicit writes",()=>{
 assert.throws(()=>config({}));assert.deepEqual(config({MONITOR_ACTIVE:"false"}),{active:false});
 assert.throws(()=>config({MONITOR_ACTIVE:"true",MONITOR_ENV:"production"}));
});
