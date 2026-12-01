import test from "node:test";
import assert from "node:assert/strict";
import {config,createHandler} from "./report-server.mjs";
import {runSample} from "./report-collector.mjs";
import {evaluate,planTransitions} from "./monitor.mjs";
import {renderMetrics} from "./managed-monitor-draft.mjs";
import {submitIsolatedMetrics} from "./managed-monitor-transport.mjs";

const T=Date.parse("2026-01-01T08:00:30Z"),now=new Date(T).toISOString();
const ids=["minute_budget","day_budget","edge_responses","new_rotation","scheduler","health"];
const project="sample-project",location="us-central1",job="fixture-refresh";
const caller=["fixture-caller",project+".iam.gserviceaccount.com"].join("@");
const env={MONITOR_ACTIVE:"true",MONITOR_ENV:"staging",MONITOR_WRITE:"false",
 MONITOR_PROJECT:project,MONITOR_LOCATION:location,COLLECTION_JOB:"fixture-collector",REFRESH_JOB:job,
 OBSERVATION_PROJECT:project,OBSERVATION_LOCATION:location,OBSERVATION_BUCKET:"fixture-observation",OBSERVATION_OBJECT:"observation-v1.json",
 HEALTH_URL:"https://fixture.invalid/healthz",HEALTH_MAX_AGE:"600",
 REPORT_ENDPOINT:"https://fixture.example.workers.dev/v1/report",REPORT_CALLER_EMAIL:caller,
 MINUTE_LIMIT:"300",DAY_LIMIT:"25000"};
const scope={active:true,environment:"staging",collectorProject:project,project,location,job,
 observation:{bucket:env.OBSERVATION_BUCKET,object:env.OBSERVATION_OBJECT},
 healthUrl:env.HEALTH_URL,maxPublicationAgeSeconds:600,reportEndpoint:env.REPORT_ENDPOINT,
 reportCallerEmail:caller,minuteLimit:300,dayLimit:25000,write:false};
const schedulerJob="projects/"+project+"/locations/"+location+"/jobs/fixture-collector";
const fixtureFindings=()=>ids.map(id=>({id,status:"ok"}));

test("scheduler rejects impossible dates while retaining valid UTC fractional timestamps",async()=>{
 const cases=[["2026-02-30T08:00:00Z",400],["2026-02-29T08:00:00Z",400],
  ["2026-01-01T24:00:00Z",400],["2028-02-29T08:00:00Z",200],
  ["2026-01-01T08:00:00Z",200],["2026-01-01T08:00:00.1Z",200],
  ["2026-01-01T08:00:00.123456789Z",200],["2026-01-01T08:00:00+00:00",400],
  ["2026-01-01T08:00:60Z",400]];
 for(const [input,want] of cases){
  let runs=0;const parsed=Date.parse(input);
  const h=createHandler({...scope,schedulerJob},{clock:()=>Number.isFinite(parsed)?parsed+30000:T,
   fetcher:()=>{assert.fail("unexpected I/O");},run:async()=>{runs++;return {status:"sample",reportStatus:"accepted"};}});
  const status=await new Promise(resolve=>h({method:"POST",url:"/v1/collect",
   headers:{"x-cloudscheduler-jobname":schedulerJob,"x-cloudscheduler-scheduletime":input,"content-length":"0"}},
   {writeHead(s){this.status=s;},end(){resolve(this.status);}}));
  assert.equal(status,want,input);assert.equal(runs,want===200?1:0,input);
 }
});

test("startup rejects malformed or incomplete downstream configuration",()=>{
 assert.deepEqual(config({MONITOR_ACTIVE:"false"}),{active:false});
 const configured=config(env);
 assert.equal(configured.schedulerJob,schedulerJob);assert.equal(configured.write,false);
 assert.equal(config({...env,MONITOR_WRITE:"true"}).write,true);
 const cases=[{REPORT_CALLER_EMAIL:caller+"@other"},{REPORT_CALLER_EMAIL:"@"+project+".iam.gserviceaccount.com"},
  {REPORT_CALLER_EMAIL:["fixture-caller","other-project.iam.gserviceaccount.com"].join("@")},
  {REPORT_ENDPOINT:"https://fixture.invalid/v1/report"},{REPORT_ENDPOINT:undefined},{OBSERVATION_BUCKET:undefined},
  {OBSERVATION_BUCKET:"https://other.invalid"},{OBSERVATION_OBJECT:"../other"},{OBSERVATION_PROJECT:undefined},
  {OBSERVATION_LOCATION:undefined},
  {HEALTH_URL:"https://fixture.invalid/other"},{HEALTH_URL:undefined},{HEALTH_MAX_AGE:"59"},{HEALTH_MAX_AGE:"86401"},
  {REFRESH_JOB:undefined},{REFRESH_JOB:"a/b"},{COLLECTION_JOB:"a/b"},{MONITOR_LOCATION:"12-region"},
  {MINUTE_LIMIT:"601"},{DAY_LIMIT:"299"},{DAY_LIMIT:"40001"},{MONITOR_WRITE:undefined},{MONITOR_ENV:"production"}];
 for(const patch of cases)assert.throws(()=>config({...env,...patch}),JSON.stringify(patch));
});

test("direct collector validates all branches and budgets before credential or I/O work",async()=>{
 const cases=[{observation:{bucket:"fixture-bucket",object:"../other"}},{reportEndpoint:"https://fixture.invalid/v1/report"},
  {reportCallerEmail:caller+"@other"},{reportCallerEmail:["fixture-caller","other-project.iam.gserviceaccount.com"].join("@")},
  {healthUrl:undefined},{job:"a/b"},{location:"12-region"},{minuteLimit:601},{dayLimit:299},{maxPublicationAgeSeconds:59}];
 for(const patch of cases){
  let credentialCalls=0,requests=0;
  await assert.rejects(runSample({...scope,...patch},{clock:()=>T,scheduledAt:T,
   getGoogleToken:async()=>{credentialCalls++;return "fixture-access";},
   fetcher:async()=>{requests++;return Response.json({}, {status:503});}}),JSON.stringify(patch));
  assert.equal(credentialCalls,0,JSON.stringify(patch));assert.equal(requests,0,JSON.stringify(patch));
 }
});

test("duplicate reports are classified only after final deadline and slot validation",async()=>{
 for(const [start,finish,want] of [[T,T+1000,"duplicate"],[T,T+30000,"deadline"],
  [Math.floor(T/300000)*300000+299000,Math.floor(T/300000)*300000+300001,"deadline"]]){
  let clock=start,requests=0,metrics=0;
  const result=await runSample(scope,{clock:()=>clock,scheduledAt:start,
   getGoogleToken:async()=>"fixture-access",confirmIsolatedWrite:true,fetcher:async(url)=>{
    requests++;
    if(url.startsWith("https://iamcredentials.googleapis.com/"))return Response.json({token:"fixture.signed.token"});
    if(url===scope.reportEndpoint){clock=finish;return Response.json({}, {status:409});}
    if(url==="https://storage.googleapis.com/storage/v1/b/fixture-observation/o/observation-v1.json?alt=media")return Response.json({}, {status:404});
    if(url===scope.healthUrl)return Response.json({}, {status:503});
    if(url.startsWith("https://monitoring.googleapis.com/"))metrics++;
    assert.fail("unexpected mock destination");
   }});
  assert.equal(result.status,want);assert.equal(metrics,0);assert.ok(requests>=2);
 }
});

test("sparse arrays cannot bypass findings or Scheduler evidence validation",()=>{
 const options={project,scope:"isolated",now};
 for(let i=0;i<ids.length;i++){
  const f=fixtureFindings();delete f[i];
  assert.throws(()=>planTransitions(f),/invalid findings/);
  assert.throws(()=>renderMetrics(f,options),/invalid findings/);
 }
 for(let i=0;i<3;i++){
  const data=Array.from({length:3},(_,j)=>({finished_at:new Date(T-j*1000).toISOString(),http_status:204}));
  delete data[i];
  const snapshot={active:true,scheduler:{ok:true,read_at:now,data}};
  assert.equal(evaluate(snapshot,{now}).find(f=>f.id==="scheduler").status,"unknown");
 }
 const prior={health:"critical",scheduler:"unknown"};
 assert.deepEqual(planTransitions(ids.map(id=>({id,status:"observed_below"})),prior),{events:[],state:prior});
});

test("metric dispatch uses one positive remaining budget per attempt",async t=>{
 const original=setTimeout,timers=[];
 t.mock.method(globalThis,"setTimeout",(...args)=>{timers.push(args[1]);return original(...args);});
 const deadline=10000,options={projectId:project,now,googleToken:"fixture-access",confirmIsolatedWrite:true,
  absoluteDeadline:deadline,deadlineMs:12000};
 for(const [times,wantedTimers,wantedState,wantedHeartbeat,wantedCalls] of [
  [[deadline],[],"not_attempted","not_attempted",0],
  [[deadline-1,deadline],[1],"accepted","not_attempted",1],
  [[deadline-10,deadline-1,deadline],[10,1],"accepted","accepted",2],
  [[NaN],[],"not_attempted","not_attempted",0]
 ]){
  timers.length=0;let reads=0,calls=0;
  const result=await submitIsolatedMetrics(fixtureFindings(),{...options,
   clock:()=>times[Math.min(reads++,times.length-1)],fetcher:async()=>{calls++;return new Response(null,{status:204});}});
  assert.deepEqual(timers,wantedTimers);assert.equal(calls,wantedCalls);
  assert.equal(result.state.status,wantedState);assert.equal(result.heartbeat.status,wantedHeartbeat);
  assert.equal(result.statePoints,wantedState==="not_attempted"?0:12);
  assert.equal(result.heartbeatPoints,wantedHeartbeat==="not_attempted"?0:1);
 }
});
