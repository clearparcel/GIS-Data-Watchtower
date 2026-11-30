import test from "node:test";
import assert from "node:assert/strict";
import {submitIsolatedMetrics} from "./managed-monitor-transport.mjs";
const now="2026-11-30T11:10:00Z",projectId="sample-project";
const ids=["minute_budget","day_budget","edge_responses","new_rotation","scheduler","health"];
const fixture=(health="critical")=>ids.map((id,i)=>({id,status:i<3?"observed_below":id==="health"?health:"ok",observed:3,private:"discard-me"}));
const cfg={projectId,now,googleToken:"fixture-test-token",confirmIsolatedWrite:true};
test("default preview and inactive never call transport",async()=>{
 const fail=()=>{throw Error("must not call");};
 assert.equal((await submitIsolatedMetrics(fixture(),{projectId,now,fetcher:fail})).mode,"preview_only");
 assert.equal((await submitIsolatedMetrics(ids.map(id=>({id,status:"disabled"})),{...cfg,fetcher:fail})).mode,"disabled");
});
test("state accepted before separate heartbeat, fixed labels and no private content",async()=>{
 const calls=[];
 const result=await submitIsolatedMetrics(fixture(),{...cfg,fetcher:async(url,opts)=>{
  assert.equal(url,"https://monitoring.googleapis.com/v3/projects/sample-project/timeSeries");
  assert.equal(opts.redirect,"error");assert.equal(opts.headers.Authorization,"Bearer fixture-test-token");
  const b=JSON.parse(opts.body);calls.push(b.timeSeries);return Response.json({});
 }});
 assert.equal(result.state.status,"accepted");assert.equal(result.heartbeat.status,"accepted");
 assert.equal(calls.length,2);assert.equal(calls[0].length,9);assert.equal(calls[1].length,1);
 assert.ok(calls.flat().every(x=>x.metric.type.startsWith("custom.googleapis.com/watchtower/edge_monitor_test_v1/")));
 assert.equal(calls[0].find(x=>x.metric.type.endsWith("/issue")&&x.metric.labels.signal==="health").points[0].value.int64Value,"1");
 assert.equal(JSON.stringify(calls).includes("discard-me"),false);
 assert.equal(JSON.stringify(calls).includes("fixture-test-token"),false);
});
test("partial, unexpected or ambiguous state handoff never sends heartbeat or retries",async()=>{
 for(const response of [Response.json({error:{code:400}},{status:400}),Response.json({unexpected:true}),new Response("bad JSON",{status:200})]){
  let n=0;const r=await submitIsolatedMetrics(fixture(),{...cfg,fetcher:async()=>{n++;return response;}});
  assert.equal(r.state.status,"not_confirmed");assert.equal(r.heartbeat.status,"not_attempted");assert.equal(n,1);
 }
 let n=0;const r=await submitIsolatedMetrics(fixture(),{...cfg,fetcher:async()=>{n++;throw Error("ambiguous");}});
 assert.equal(r.heartbeat.status,"not_attempted");assert.equal(n,1);
});
test("stalled response body is cancelled and heartbeat held",{timeout:2000},async()=>{
 let calls=0,cancelled=0;
 const response=new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array([123]));},cancel(){cancelled++;}}));
 const r=await submitIsolatedMetrics(fixture(),{...cfg,deadlineMs:40,fetcher:async()=>{calls++;return response;}});
 assert.equal(r.state.status,"not_confirmed");assert.equal(r.heartbeat.status,"not_attempted");assert.equal(calls,1);assert.equal(cancelled,1);
});
test("uncertain heartbeat does not retry state or heartbeat",async()=>{
 let calls=0;
 const r=await submitIsolatedMetrics(fixture("ok"),{...cfg,fetcher:async()=>{calls++;if(calls===1)return Response.json({});throw Error("ambiguous heartbeat");}});
 assert.equal(r.state.status,"accepted");assert.equal(r.heartbeat.status,"not_confirmed");assert.equal(calls,2);
});
test("invalid scope and token rejected before transport",async()=>{
 const fetcher=()=>{throw Error("must not call");};
 await assert.rejects(submitIsolatedMetrics(fixture(),{...cfg,projectId:"bad/project",fetcher}));
 await assert.rejects(submitIsolatedMetrics(fixture(),{...cfg,googleToken:"",fetcher}));
});
