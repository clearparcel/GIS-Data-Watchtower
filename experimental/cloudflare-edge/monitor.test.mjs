import test from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,writeFile,readFile,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {evaluate,planTransitions,renderTestDigest,rehearseTestDelivery} from "./monitor.mjs";
const now="2026-11-30T08:10:00Z",t=Date.parse(now);
const iso=ms=>new Date(ms).toISOString();
const q=data=>({ok:true,read_at:now,rows:data.length,data});
const minute=Math.floor(t/60000),day=Math.floor(t/86400000);
function fixture(){
  return {active:true,queries:{
    minute:q(Array.from({length:5},(_,i)=>({double4:minute-3-i,"max(double2)":10+i}))),
    day:q([{double5:day,"max(double3)":400}]),
    results:q([{blob1:"upstream_2xx",estimated_count:8}]),
    rotation:q([{blob2:"accepted",last_new_rotation:"2026-11-30 08:00:38"}])
  },scheduler:{ok:true,read_at:now,data:[{finished_at:"2026-11-30T08:00:40Z",http_status:204}]},
  health:{checked_at:"2026-11-30T08:09:30Z",status:200,body_ok:true}};
}
const run=(s,options={})=>Object.fromEntries(evaluate(s,{now,...options}).map(f=>[f.id,f]));
test("normal observations distinguish lower bounds from confirmed health",()=>{
  const f=run(fixture());
  for(const id of ["minute_budget","day_budget","edge_responses"])assert.equal(f[id].status,"observed_below");
  for(const id of ["new_rotation","scheduler","health"])assert.equal(f[id].status,"ok");
  assert.equal(f.new_rotation.observed,9);
});
test("80 percent warns and observed ceiling is critical; row order irrelevant",()=>{
  const s=fixture();s.queries.minute.data.reverse();s.queries.minute.data[0]["max(double2)"]=240;
  s.queries.day.data[0]["max(double3)"]=25000;
  assert.equal(run(s).minute_budget.status,"warning");assert.equal(run(s).day_budget.status,"critical");
  s.queries.minute.data[0]["max(double2)"]=300;assert.equal(run(s).minute_budget.status,"critical");
});
test("lagged and missing buckets are not treated as zero or healthy",()=>{
  const s=fixture();s.queries.minute=q([{double4:minute,"max(double2)":600},{double4:minute-3,"max(double2)":1}]);
  s.queries.day=q([{double5:day-1,"max(double3)":40000}]);
  assert.equal(run(s).minute_budget.status,"unknown");assert.equal(run(s).day_budget.status,"unknown");
  s.queries.minute.data[1]["max(double2)"]=240;assert.equal(run(s).minute_budget.status,"warning");
});
test("stale, failed, truncated, duplicate and invalid query evidence is unknown",()=>{
  for(const change of [
    s=>{s.queries.minute.ok=false;},
    s=>{s.queries.minute.read_at=iso(t-6*60000);},
    s=>{s.queries.minute.rows=99;},
    s=>{s.queries.minute=q(Array.from({length:65},(_,i)=>({double4:minute-i,"max(double2)":1})));},
    s=>{s.queries.minute.data[0].double4=s.queries.minute.data[1].double4;},
    s=>{s.queries.minute.data[0]["max(double2)"]=Infinity;}
  ]){const s=fixture();change(s);assert.equal(run(s).minute_budget.status,"unknown");}
});
test("sampled adverse outcomes warn; no results and invalid labels stay unknown",()=>{
  const s=fixture();s.queries.results=q([{blob1:"global_limited",estimated_count:32}]);
  assert.equal(run(s).edge_responses.status,"warning");
  s.queries.results=q([]);assert.equal(run(s).edge_responses.status,"unknown");
  s.queries.results=q([{blob1:"unexpected",estimated_count:1}]);assert.equal(run(s).edge_responses.status,"unknown");
});
test("only new rotations count; 40-minute age boundary and invalid times",()=>{
  const s=fixture();s.queries.rotation=q([{blob2:"accepted",last_new_rotation:iso(t-40*60000)}]);
  assert.equal(run(s).new_rotation.status,"critical");
  s.queries.rotation=q([{blob2:"duplicate",last_new_rotation:now}]);assert.equal(run(s).new_rotation.status,"unknown");
  s.queries.rotation=q([]);assert.equal(run(s).new_rotation.status,"unknown");
  s.queries.rotation=q([{blob2:"accepted",last_new_rotation:"2026-02-30 08:00:00"}]);assert.equal(run(s).new_rotation.status,"unknown");
  s.queries.rotation=q([{blob2:"accepted",last_new_rotation:iso(t+1000)}]);assert.equal(run(s).new_rotation.status,"unknown");
});
test("scheduler latest result and health body are independent of rotation",()=>{
  const s=fixture();s.scheduler.data.push({finished_at:"2026-11-30T08:09:00Z",http_status:401});
  s.health.body_ok=false;
  assert.equal(run(s).scheduler.status,"critical");assert.equal(run(s).health.status,"critical");assert.equal(run(s).new_rotation.status,"ok");
  s.scheduler.data=[{finished_at:iso(t-31*60000),http_status:204}];
  assert.equal(run(s).scheduler.status,"unknown");
  s.health.checked_at=iso(t-6*60000);assert.equal(run(s).health.status,"unknown");
});
test("inactive and missing evidence are distinct; malformed configuration rejected",()=>{
  assert.ok(evaluate({active:false},{now}).every(f=>f.status==="disabled"));
  assert.ok(evaluate({active:true},{now}).every(f=>f.status==="unknown"));
  assert.throws(()=>evaluate({},{now}));assert.throws(()=>evaluate({active:true},{now,minuteLimit:601}));
});
test("transition preview deduplicates repeated alerts and does not manufacture recovery",()=>{
  const s=fixture();s.health.status=503;s.queries.day.data[0]["max(double3)"]=20000;
  let p=planTransitions(evaluate(s,{now}));assert.deepEqual(p.events,[{id:"day_budget",kind:"warning"},{id:"health",kind:"critical"}]);
  assert.deepEqual(planTransitions(evaluate(s,{now}),p.state).events,[]);
  s.queries.day.data[0]["max(double3)"]=1;s.health.checked_at=iso(t-6*60000);
  p=planTransitions(evaluate(s,{now}),p.state);assert.deepEqual(p.events,[{id:"health",kind:"unknown"}]);
  assert.equal(p.state.day_budget,"warning");
  const inactive=planTransitions(evaluate({active:false},{now}),p.state);assert.deepEqual(inactive.events,[]);assert.deepEqual(inactive.state,p.state);
  s.health={checked_at:now,status:200,body_ok:true};
  p=planTransitions(evaluate(s,{now}),p.state);assert.deepEqual(p.events,[{id:"health",kind:"recovery"}]);assert.equal(p.state.health,undefined);
});
test("synthetic receiver gets labeled failure and recovery; no implicit send or retry",async()=>{
  const dir=await mkdtemp(join(tmpdir(),"watchtower-edge-test-"));let calls=0;
  const receiver=async digest=>{await writeFile(join(dir,"message-"+(++calls)+".json"),JSON.stringify(digest));return true;};
  try{
    const events=[{id:"health",kind:"critical"},{id:"new_rotation",kind:"unknown"}];
    assert.equal((await rehearseTestDelivery(events,{receiver})).status,"not_requested");assert.equal(calls,0);
    assert.equal((await rehearseTestDelivery(events,{confirmTest:true,receiver})).status,"accepted_by_test_receiver");
    const actual=JSON.parse(await readFile(join(dir,"message-1.json"),"utf8"));
    assert.deepEqual(actual,renderTestDigest(events));assert.match(actual.subject,/^TEST - /);
    assert.equal((await rehearseTestDelivery([{id:"health",kind:"recovery"}],{confirmTest:true,receiver})).status,"accepted_by_test_receiver");
    assert.match(JSON.parse(await readFile(join(dir,"message-2.json"),"utf8")).body,/health: recovery/);
    assert.equal((await rehearseTestDelivery([],{confirmTest:true,receiver})).status,"nothing_to_send");
    let failures=0;assert.equal((await rehearseTestDelivery(events,{confirmTest:true,receiver:async()=>{failures++;throw Error("fixture");}})).status,"unconfirmed");assert.equal(failures,1);
    assert.throws(()=>renderTestDigest([{id:"arbitrary",kind:"critical"}]));
    assert.throws(()=>renderTestDigest([events[0],events[0]]));
  }finally{await rm(dir,{recursive:true,force:true});}
});


test("end-to-end preview sends only one synthetic failure and one confirmed recovery",async()=>{
  const s=fixture(),received=[];
  const receiver=async digest=>{received.push(digest);return true;};
  s.health.status=503;
  let plan=planTransitions(evaluate(s,{now}));
  assert.equal((await rehearseTestDelivery(plan.events,{confirmTest:true,receiver})).status,"accepted_by_test_receiver");
  plan=planTransitions(evaluate(s,{now}),plan.state);
  assert.equal((await rehearseTestDelivery(plan.events,{confirmTest:true,receiver})).status,"nothing_to_send");
  s.health={checked_at:now,status:200,body_ok:true};
  plan=planTransitions(evaluate(s,{now}),plan.state);
  assert.equal((await rehearseTestDelivery(plan.events,{confirmTest:true,receiver})).status,"accepted_by_test_receiver");
  assert.deepEqual(received.map(m=>m.body.split("\n").at(-1)),["health: critical","health: recovery"]);
});
