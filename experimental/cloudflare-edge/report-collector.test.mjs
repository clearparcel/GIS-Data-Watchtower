import test from "node:test";
import assert from "node:assert/strict";
import {validateReport,pullReport} from "./report-client.mjs";
import {runSample} from "./report-collector.mjs";
import {AUDIENCE} from "./report-auth.mjs";
const now=Date.parse("2026-01-01T08:00:30.000Z"),clock=()=>now,iso=new Date(now).toISOString(),slot=Math.floor(now/300000);
const report={version:1,scope:"staging",slot,started_at:iso,queries:{
 minute:{ok:true,rows:1,read_at:iso,data:[{double4:Math.floor(now/60000)-4,"max(double2)":300}]},
 day:{ok:true,rows:1,read_at:iso,data:[{double5:Math.floor(now/86400000),"max(double3)":300}]},
 results:{ok:false},rotation:{ok:true,rows:1,read_at:iso,data:[{blob2:"accepted",last_new_rotation:iso}]}
}};
const scope={active:true,environment:"staging",project:"sample-project",location:"us-central1",job:"fixture-refresh",
 logView:"projects/sample-project/locations/global/buckets/_Default/views/fixture-refresh",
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
function fixture(status=200){
 const calls=[];
 const fetcher=async(url,opts)=>{
  calls.push({url,opts});assert.equal(opts.redirect,url.startsWith("https://iamcredentials.googleapis.com/")||url===scope.reportEndpoint?"manual":"error");
  if(url.startsWith("https://iamcredentials.googleapis.com/")){
   assert.equal(opts.headers.Authorization,"Bearer fixture-access");
   assert.deepEqual(JSON.parse(opts.body),{audience:AUDIENCE,includeEmail:true});
   return Response.json({token:"fixture.signed.token"});
  }
  if(url===scope.reportEndpoint){assert.equal(opts.headers.Authorization,"Bearer fixture.signed.token");return status===200?Response.json(report):Response.json({}, {status});}
  if(url==="https://logging.googleapis.com/v2/entries:list"){
   const body=JSON.parse(opts.body);assert.deepEqual(body.resourceNames,[scope.logView]);assert.ok(body.filter.includes('resource.labels.job_id = "fixture-refresh"'));return Response.json({entries:[]});
  }
  if(url===scope.healthUrl){assert.equal(opts.headers.Authorization,undefined);return Response.json({status:"ok",directory_status:"available",public_published_at:iso,age_seconds:0});}
  if(url==="https://monitoring.googleapis.com/v3/projects/sample-project/timeSeries")return Response.json({});
  throw Error("unexpected network call");
 };
 return {calls,fetcher};
}
const opts={clock,scheduledAt:slot*300000,getGoogleToken:async()=>"fixture-access",confirmIsolatedWrite:true};
test("collector uses scoped log view, report-only token, six signals and state-before-heartbeat",async()=>{
 const {calls,fetcher}=fixture();
 const r=await runSample(scope,{...opts,fetcher});
 assert.equal(r.reportStatus,"accepted");assert.equal(r.findings.length,6);
 assert.equal(r.findings.find(x=>x.id==="minute_budget").status,"critical");
 assert.equal(r.findings.find(x=>x.id==="health").status,"ok");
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
test("inactive or stale schedule makes no requests; wrong endpoint or broad log scope rejected",async()=>{
 const {calls,fetcher}=fixture();const o={...opts,fetcher,getGoogleToken:()=>{throw Error("must not read");}};
 assert.equal((await runSample({...scope,active:false},o)).status,"disabled");
 assert.equal((await runSample(scope,{...o,scheduledAt:(slot-1)*300000})).status,"stale_schedule");
 assert.equal(calls.length,0);
 await assert.rejects(pullReport({endpoint:"https://example.com/v1/report",callerEmail:scope.reportCallerEmail,googleToken:"fixture-access",slot},{clock,fetcher}));
 await assert.rejects(runSample({...scope,logView:"projects/sample-project"},{...opts,fetcher}));
});
