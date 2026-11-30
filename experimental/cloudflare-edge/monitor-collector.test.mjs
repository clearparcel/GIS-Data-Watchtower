import test from "node:test";
import assert from "node:assert/strict";
import {collect} from "./monitor-collector.mjs";
import {evaluate} from "./monitor.mjs";
const now="2026-11-30T08:10:00Z",t=Date.parse(now),clock=()=>t;
const scope={active:true,account:"a".repeat(32),edgeDataset:"edge_fixture",refreshDataset:"refresh_fixture",
  project:"sample-project",location:"us-central1",job:"refresh-fixture",healthUrl:"https://edge.example.invalid/healthz",maxPublicationAgeSeconds:1800};
const minute=Math.floor(t/60000),day=Math.floor(t/86400000);
const response=data=>Response.json({rows:data.length,data});
const attempt={timestamp:"2026-11-30T08:00:40.688542474Z",resource:{type:"cloud_scheduler_job",labels:{project_id:scope.project,location:scope.location,job_id:scope.job}},
  jsonPayload:{"@type":"type.googleapis.com/google.cloud.scheduler.logging.AttemptFinished",jobName:"projects/sample-project/locations/us-central1/jobs/refresh-fixture",debugInfo:"URL_CRAWLED. Original HTTP response code number = 204",url:"fixture-ignored"}};
const health={status:"ok",directory_status:"available",public_published_at:"2026-11-30T08:05:00.000000+00:00",age_seconds:300};
function mock(change={}){
  const calls=[];
  const fetcher=async(url,opts)=>{
    calls.push({url,opts});
    assert.equal(opts.redirect,"error");assert.equal(opts.cache,"no-store");assert.ok(opts.signal);
    if(url.startsWith("https://api.cloudflare.com/")){
      assert.equal(url,"https://api.cloudflare.com/client/v4/accounts/"+scope.account+"/analytics_engine/sql");
      assert.equal(opts.headers.Authorization,"Bearer cf-fixture");assert.equal(opts.method,"POST");
      if(opts.body.includes("GROUP BY double4"))return change.minute??response(Array.from({length:5},(_,i)=>({double4:minute-3-i,"max(double2)":12,extra:"ignored"})));
      if(opts.body.includes("GROUP BY double5"))return response([{double5:day,"max(double3)":300}]);
      if(opts.body.includes("GROUP BY blob1"))return change.results??response([{blob1:"upstream_2xx",estimated_count:4}]);
      assert.ok(opts.body.includes("blob2 = 'accepted'"));
      return response([{blob2:"accepted",last_new_rotation:"2026-11-30 08:00:38"}]);
    }
    if(url==="https://logging.googleapis.com/v2/entries:list"){
      assert.equal(opts.headers.Authorization,"Bearer google-fixture");
      const b=JSON.parse(opts.body);assert.deepEqual(b.resourceNames,["projects/sample-project"]);assert.equal(b.pageSize,20);
      assert.ok(b.filter.includes('resource.labels.job_id = "refresh-fixture"'));assert.ok(b.filter.includes('resource.labels.location = "us-central1"'));
      return Response.json(change.logs??{entries:[attempt]});
    }
    assert.equal(url,scope.healthUrl);assert.equal(opts.method,"GET");assert.equal(opts.headers.Authorization,undefined);
    if(change.healthError)throw Error("fixture transport");
    return Response.json(change.health??health,{status:change.healthStatus??200});
  };
  return {fetcher,calls};
}
const run=(fetcher,s=scope)=>collect(s,{cfToken:"cf-fixture",googleToken:"google-fixture",fetcher,clock});
test("collector reads only six fixed requests, projects fields, and drives the evaluator",async()=>{
  const {fetcher,calls}=mock();const s=await run(fetcher);
  assert.equal(calls.length,6);assert.equal(s.health.body_ok,true);
  assert.deepEqual(s.scheduler.data,[{finished_at:"2026-11-30T08:00:40.688Z",http_status:204}]);
  assert.equal(s.queries.minute.data[0].extra,undefined);
  const findings=evaluate(s,{now});assert.ok(findings.every(x=>["ok","observed_below"].includes(x.status)));
  for(const privateValue of ["cf-fixture","google-fixture","fixture-ignored"])assert.equal(JSON.stringify(s).includes(privateValue),false);
});
test("disabled deployment does not read, probe or need credentials",async()=>{
  const {fetcher,calls}=mock();assert.deepEqual(await collect({active:false},{fetcher,clock}),{active:false});assert.equal(calls.length,0);
});
test("scope validation rejects injection and ambiguous destinations before any request",async()=>{
  const {fetcher,calls}=mock();
  for(const extra of [{edgeDataset:"edge; DROP"},{refreshDataset:scope.edgeDataset},{job:'a" OR true'},{healthUrl:"https://edge.example.invalid/healthz?x=1"},{healthUrl:"http://edge.example.invalid/healthz"}])
    await assert.rejects(run(fetcher,{...scope,...extra}));
  assert.equal(calls.length,0);
});
test("invalid or truncated analytics never becomes a successful query",async()=>{
  for(const invalid of [Response.json({rows:2,data:[]}),response([{double4:minute,"max(double2)":"bad"}]),new Response("x".repeat(262145)),new Response(null,{status:403})]){
    const {fetcher}=mock({minute:invalid});const s=await run(fetcher);assert.deepEqual(s.queries.minute,{ok:false});assert.equal(s.health.body_ok,true);
  }
  const {fetcher}=mock({results:response([{blob1:"unrecognized-private-value",estimated_count:1}])});
  assert.deepEqual((await run(fetcher)).queries.results,{ok:false});
});
test("log scope, paging, timestamps and missing status fail closed",async()=>{
  for(const logs of [{entries:[attempt],nextPageToken:"more"},{entries:[{...attempt,resource:{...attempt.resource,labels:{...attempt.resource.labels,job_id:"other"}}}]},{entries:[{...attempt,timestamp:"2026-11-30T06:00:00Z"}]},{entries:[{...attempt,jsonPayload:{...attempt.jsonPayload,debugInfo:"no HTTP status"}}]}]){
    const {fetcher}=mock({logs});assert.deepEqual((await run(fetcher)).scheduler,{ok:false});
  }
});
test("health checks reject malformed, stale, contradictory and unavailable data",async()=>{
  for(const h of [{...health,status:"degraded"},{...health,age_seconds:0},{...health,public_published_at:"2026-11-30T07:00:00Z",age_seconds:4200},{...health,directory_status:"missing"}]){
    const {fetcher}=mock({health:h});assert.equal((await run(fetcher)).health.body_ok,false);
  }
  assert.equal((await run(mock({healthStatus:503}).fetcher)).health.status,503);
  assert.equal((await run(mock({healthError:true}).fetcher)).health,null);
});


test("collected evidence can flow into a separate durable test outbox without credentials",async()=>{
  const {mkdtemp,rm}=await import("node:fs/promises");
  const {tmpdir}=await import("node:os");
  const {join}=await import("node:path");
  const {TestLedger,deliverTest}=await import("./monitor-ledger.mjs");
  const dir=await mkdtemp(join(tmpdir(),"watchtower-collector-outbox-"));
  const ledger=new TestLedger(join(dir,"test.sqlite"),"test-integrated");
  const received=[];
  try{
    const s=await run(mock({healthStatus:503}).fetcher);
    assert.deepEqual(ledger.enqueue(s,{now}).events,[{id:"health",kind:"critical"}]);
    assert.equal((await deliverTest(ledger,{now:()=>now,confirmTest:true,receiver:async d=>{received.push(d);return true;}})).status,"sent");
    assert.match(received[0].body,/health: critical/);
    assert.equal((await deliverTest(ledger,{now:()=>now,confirmTest:true,receiver:async()=>{throw Error("must not send twice");}})).status,"empty");
    assert.ok(!JSON.stringify(ledger.list()).includes("cf-fixture"));
  }finally{ledger.close();await rm(dir,{recursive:true,force:true});}
});


test("the full response deadline cancels a stalled body and bounds stalled headers", {timeout:2000},async()=>{
  let cancelled=0;
  const stalled=new Response(new ReadableStream({start(c){c.enqueue(new Uint8Array([123]));},cancel(){cancelled++;}}));
  const base=mock({minute:stalled});
  const s=await collect(scope,{cfToken:"cf-fixture",googleToken:"google-fixture",clock,timeoutMs:40,fetcher:base.fetcher});
  assert.deepEqual(s.queries.minute,{ok:false});
  assert.equal(cancelled,1);
  assert.equal(s.health.body_ok,true);
  const f=mock();
  const h=await collect(scope,{cfToken:"cf-fixture",googleToken:"google-fixture",clock,timeoutMs:40,
    fetcher:(url,opts)=>url===scope.healthUrl?new Promise(()=>{}):f.fetcher(url,opts)});
  assert.equal(h.health,null);assert.equal(h.queries.minute.ok,true);
});
