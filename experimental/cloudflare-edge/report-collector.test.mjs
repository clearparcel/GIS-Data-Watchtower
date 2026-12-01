import test from "node:test";
import assert from "node:assert/strict";
import {validateReport,validateReceivedReport,pullReport} from "./report-client.mjs";
import {runSample} from "./report-collector.mjs";
import {AUDIENCE} from "./report-auth.mjs";
const now=Date.parse("2026-01-01T08:00:30.000Z"),clock=()=>now,iso=new Date(now).toISOString(),slot=Math.floor(now/300000);
const report={version:1,scope:"staging",slot,started_at:iso,queries:{
 minute:{ok:true,rows:1,read_at:iso,data:[{double4:Math.floor(now/60000)-4,"max(double2)":300}]},
 day:{ok:true,rows:1,read_at:iso,data:[{double5:Math.floor(now/86400000),"max(double3)":300}]},
 results:{ok:false},rotation:{ok:true,rows:1,read_at:iso,data:[{blob2:"accepted",last_new_rotation:iso}]}
}};
const scope={active:true,environment:"staging",collectorProject:"sample-project",project:"source-project",location:"us-central1",job:"fixture-refresh",
 observation:{bucket:"fixture-observation",object:"state/observation-v1.json"},
 healthUrl:"https://fixture.invalid/healthz",maxPublicationAgeSeconds:600,
 reportEndpoint:"https://fixture.example.workers.dev/v1/report",reportCallerEmail:["fixture-caller","sample-project.iam.gserviceaccount.com"].join("@")};
test("strict report validation prevents invalid windows, fields, stale slots and duplicates",()=>{
 assert.equal(validateReport(report,{slot,now}).minute.data[0]["max(double2)"],300);
 for(const alter of [
  r=>r.scope="production",r=>r.slot--,r=>r.started_at=new Date(now-31000).toISOString(),
  r=>r.queries.minute.data[0].double4-=200,r=>r.queries.minute.data[0].raw="discard",
  r=>{r.queries.minute.data.push(r.queries.minute.data[0]);r.queries.minute.rows=2;},
  r=>r.queries.rotation.data[0].last_new_rotation=new Date(now+1).toISOString(),
  r=>r.queries.results={ok:true,rows:1,read_at:iso,data:[{blob1:"unknown",estimated_count:1}]},
  r=>r.queries.minute.read_at=new Date(now+1).toISOString()
 ]){const r=structuredClone(report);alter(r);assert.throws(()=>validateReport(r,{slot,now}));}
});
function futureReport(start=now,lead=429,which="day"){
 const r=structuredClone(report);
 r.started_at=new Date(start).toISOString();r.slot=Math.floor(start/300000);
 for(const q of Object.values(r.queries))if(q.ok)q.read_at=r.started_at;
 r.queries[which].read_at=new Date(start+lead).toISOString();
 return r;
}
test("strict report validation rejects future start and query completion without tolerance",()=>{
 assert.throws(()=>validateReport(futureReport(now,1),{slot,now}),/read time/);
 assert.throws(()=>validateReport(futureReport(now+1,0),{slot,now}),/stale report/);
 assert.throws(()=>validateReport(report,{slot,now:NaN}),/stale report/);
});
test("received report waits once, then uses the actual local clock and complete strict validation",async t=>{
 let local=now,waits=0;
 t.mock.method(globalThis,"setTimeout",(fn,ms)=>{assert.equal(ms,1000);waits++;queueMicrotask(()=>{local+=1000;fn();});});
 const r=futureReport(now-290,719); // observed pattern: query completion 429 ms ahead
 r.queries.minute.read_at=new Date(now+281).toISOString();
 r.queries.rotation.read_at=new Date(now+191).toISOString();
 r.queries.rotation.data[0].last_new_rotation=r.started_at;
 r.queries.results={ok:true,rows:0,read_at:new Date(now+337).toISOString(),data:[]};
 assert.throws(()=>validateReport(r,{slot,now:local}),/read time/);
 const q=await validateReceivedReport(r,{slot,clock:()=>local,deadline:now+3000});
 assert.equal(waits,1);assert.equal(local,now+1000);assert.ok(Object.values(q).every(x=>x.ok));
 await validateReceivedReport(report,{slot,clock:()=>local,deadline:now+3000});
 assert.equal(waits,1);
});
test("no hold for malformed, over-window, excessive future, stale or insufficient-budget reports",async t=>{
 let waits=0;
 t.mock.method(globalThis,"setTimeout",()=>{waits++;assert.fail("must not wait");});
 const cases=[
  [futureReport(now,1001),now,now+5000],
  [futureReport(now+1001,0),now,now+5000],
  [futureReport(now-31000,1),now,now+5000],
  [futureReport(now,429),now,now+1000],
  [futureReport(now,429),now,now],
  [futureReport(now,429),now,NaN],
  [futureReport(now,429),now+300000,now+305000],
 ];
 const malformed=futureReport(now,429);malformed.queries.rotation.data[0].raw="unexpected";
 cases.push([malformed,now,now+5000]);
 const impossible=futureReport(now,429);impossible.queries.rotation.read_at=new Date(now-1).toISOString();
 cases.push([impossible,now,now+5000]);
 const tooLong=futureReport(now-13000,13001);cases.push([tooLong,now,now+5000]);
 const laterFuture=futureReport(now,429);laterFuture.queries.rotation.read_at=new Date(now+1001).toISOString();
 cases.push([laterFuture,now,now+5000]);
 const edge=(slot+1)*300000-500,nearBoundary=futureReport(edge,400);cases.push([nearBoundary,edge,edge+5000]);
 for(const [r,local,deadline] of cases)await assert.rejects(validateReceivedReport(r,{slot,clock:()=>local,deadline}));
 assert.equal(waits,0);
});
test("a single hold fails closed on frozen/backward clocks, expired deadlines, slot rollover and aging",async t=>{
 let local=now,next=now,waits=0;
 t.mock.method(globalThis,"setTimeout",(fn,ms)=>{assert.equal(ms,1000);waits++;queueMicrotask(()=>{local=next;fn();});});
 for(const [after,deadline] of [[now,now+3000],[now-1,now+3000],[now+3000,now+3000],[(slot+1)*300000,now+300000]]){
  local=now;next=after;await assert.rejects(validateReceivedReport(futureReport(now,429),{slot,clock:()=>local,deadline}));
 }
 // A forward clock adjustment can age an otherwise valid report out.
 local=now;next=now+30001;
 await assert.rejects(validateReceivedReport(futureReport(now,429),{slot,clock:()=>local,deadline:now+60000}),/stale report/);
 assert.equal(waits,5);
});
test("real timer holds once and validates against a moving receiver clock",async()=>{
 const began=performance.now(),clock=()=>now+Math.floor(performance.now()-began);
 const r=futureReport(now,429);
 assert.throws(()=>validateReport(r,{slot,now:clock()}),/read time/);
 const result=await validateReceivedReport(r,{slot,clock,deadline:now+5000});
 assert.ok(performance.now()-began>=950);
 assert.equal(result.day.ok,true);
});
test("pullReport holds a valid HTTP response locally without repeating mint or report requests",async t=>{
 let local=now,waits=0,calls=0;const nativeTimer=globalThis.setTimeout;
 t.mock.method(globalThis,"setTimeout",(fn,ms,...args)=>{
  if(ms===1000){waits++;queueMicrotask(()=>{local+=1000;fn(...args);});return;}
  return nativeTimer(fn,ms,...args);
 });
 const target={endpoint:scope.reportEndpoint,callerEmail:scope.reportCallerEmail,googleToken:"fixture-access",slot};
 const r=await pullReport(target,{clock:()=>local,deadline:now+5000,fetcher:async url=>{
  calls++;if(url.startsWith("https://iamcredentials.googleapis.com/"))return Response.json({token:"fixture.signed.token"});
  assert.equal(url,scope.reportEndpoint);return Response.json(futureReport(now,429));
 }});
 assert.equal(r.status,"accepted");assert.equal(calls,2);assert.equal(waits,1);
});
function fixture(status=200){
 const calls=[];
 const fetcher=async(url,opts)=>{
  calls.push({url,opts});assert.equal(opts.redirect,url.startsWith("https://iamcredentials.googleapis.com/")||url.startsWith("https://storage.googleapis.com/")||url===scope.reportEndpoint?"manual":"error");
  if(url.startsWith("https://iamcredentials.googleapis.com/")){
   assert.equal(opts.headers.Authorization,"Bearer fixture-access");
   assert.deepEqual(JSON.parse(opts.body),{audience:AUDIENCE,includeEmail:true});
   return Response.json({token:"fixture.signed.token"});
  }
  if(url===scope.reportEndpoint){assert.equal(opts.headers.Authorization,"Bearer fixture.signed.token");return status===200?Response.json(report):Response.json({}, {status});}
  if(url==="https://storage.googleapis.com/storage/v1/b/fixture-observation/o/state%2Fobservation-v1.json?alt=media"){
   assert.equal(opts.method,"GET");assert.equal(opts.headers.Authorization,"Bearer fixture-access");
   return Response.json({version:1,scope:{project:scope.project,location:scope.location,job:scope.job},
    attempts:[{id:"x".repeat(43),finished_at:iso,http_status:204}],incomplete_through:null});
  }
  if(url===scope.healthUrl){assert.equal(opts.headers.Authorization,undefined);return Response.json({status:"ok",directory_status:"available",public_published_at:iso,age_seconds:0});}
  if(url==="https://monitoring.googleapis.com/v3/projects/sample-project/timeSeries")return Response.json({});
  throw Error("unexpected network call");
 };
 return {calls,fetcher};
}
const opts={clock,scheduledAt:slot*300000,getGoogleToken:async()=>"fixture-access",confirmIsolatedWrite:true};
test("collector reads one exact observation, uses the report-only token, and sends state before heartbeat",async()=>{
 const {calls,fetcher}=fixture();
 const r=await runSample(scope,{...opts,fetcher});
 assert.equal(r.reportStatus,"accepted");assert.equal(r.findings.length,6);
 assert.equal(r.findings.find(x=>x.id==="minute_budget").status,"critical");
 assert.equal(r.findings.find(x=>x.id==="health").status,"ok");
 assert.equal(r.findings.find(x=>x.id==="scheduler").status,"unknown");
 assert.equal(calls.filter(x=>x.url.startsWith("https://storage.googleapis.com/")).length,1);
 assert.equal(calls.filter(x=>x.url.startsWith("https://logging.googleapis.com/")).length,0);
 assert.equal(r.write.heartbeat.status,"accepted");
 const writes=calls.filter(x=>x.url.includes("monitoring.googleapis.com"));
 assert.equal(writes.length,2);assert.ok(JSON.parse(writes[0].opts.body).timeSeries.every(x=>x.points[0].interval.endTime===new Date(slot*300000).toISOString()));
 assert.equal(JSON.parse(writes[1].opts.body).timeSeries.length,1);
});
test("duplicate slot performs no metric writes; unavailable report stays unknown",async()=>{
 for(const status of [409,503]){
  const {calls,fetcher}=fixture(status);const r=await runSample(scope,{...opts,fetcher});
  if(status===409){assert.equal(r.status,"duplicate");assert.equal(calls.filter(x=>x.url.includes("monitoring.googleapis.com")).length,0);}
  else {assert.equal(r.reportStatus,"unavailable");assert.ok(r.findings.slice(0,4).every(x=>x.status==="unknown"));assert.equal(r.findings.find(x=>x.id==="health").status,"ok");}
  assert.equal(calls.filter(x=>x.url===scope.reportEndpoint).length,1);
 }
});
test("report client rejects redirects from mint and report endpoints without following or retrying",async()=>{
 const target={endpoint:scope.reportEndpoint,callerEmail:scope.reportCallerEmail,googleToken:"fixture-access",slot};
 for(const redirectStage of ["mint","report"]){
  const calls=[];
  const result=await pullReport(target,{clock,fetcher:async(url,opts)=>{
   calls.push(url);assert.equal(opts.redirect,"manual");
   if(url.startsWith("https://iamcredentials.googleapis.com/")&&redirectStage==="report")return Response.json({token:"fixture.signed.token"});
   return new Response(null,{status:307,headers:{Location:"https://other.invalid"}});
  }});
  assert.deepEqual(result,{status:"unavailable"});
  assert.equal(calls.length,redirectStage==="mint"?1:2);
  assert.ok(calls.every(url=>url!=="https://other.invalid"));
 }
});
test("inactive or stale schedule makes no requests and invalid destinations are rejected",async()=>{
 const {calls,fetcher}=fixture();const o={...opts,fetcher,getGoogleToken:()=>{throw Error("must not read");}};
 assert.equal((await runSample({...scope,active:false},o)).status,"disabled");
 assert.equal((await runSample(scope,{...o,scheduledAt:(slot-1)*300000})).status,"stale_schedule");
 assert.equal(calls.length,0);
 await assert.rejects(pullReport({endpoint:"https://example.com/v1/report",callerEmail:scope.reportCallerEmail,googleToken:"fixture-access",slot},{clock,fetcher}));
 await assert.rejects(runSample({...scope,observation:{bucket:scope.observation.bucket,object:"../other"}},{...opts,fetcher}));
});
