import test from "node:test";
import assert from "node:assert/strict";
import {collectKeyless,projectQuery,fixedQueries,evaluateKeyless} from "./monitor-keyless.mjs";
const now="2026-01-01T08:04:00.000Z",ms=Date.parse(now),clock=()=>ms;
const scope={active:true,edgeDataset:"fixture_edge",refreshDataset:"fixture_refresh"};
const cfg={now,minuteLimit:12,dayLimit:500,project:"sample-project"};
const synthetic={
 minute:{rows:2,data:[{bucket:Math.floor(ms/60000)-4,units:3},{bucket:Math.floor(ms/60000)-3,units:5}]},
 day:{rows:1,data:[{bucket:Math.floor(ms/86400000),units:220}]},
 results:{rows:1,data:[{category:"upstream_2xx",estimated_count:9}]},
 rotation:{rows:1,data:[{category:"accepted",last_new_rotation:"2026-01-01T08:00:10Z"}]}
};
const binding={query:async({query})=>synthetic[query.includes("GROUP BY double4")?"minute":query.includes("GROUP BY double5")?"day":query.includes("GROUP BY blob1")?"results":"rotation"]};
const scheduler={ok:true,read_at:now,data:[{finished_at:"2026-01-01T08:00:15.123Z",http_status:204}]};
const health={checked_at:now,status:200,body_ok:true};
test("fixed parameterized native SQL and correct windows",()=>{
 const q=fixedQueries(scope,ms);
 assert.equal(Object.keys(q).length,4);
 for(const x of Object.values(q)){assert.match(x.query,/^SELECT /);assert.ok(x.query.includes("$start")&&x.query.includes("$end"));assert.ok(!x.query.includes("_sample_interval"));assert.equal(x.params.end,now);}
 assert.match(q.minute.query,/APPROX_MAX\(double2\)/);
 assert.match(q.rotation.query,/APPROX_MAX\(timestamp\)/);
 assert.match(q.results.query,/SUM\(double1\)/);
 assert.equal(Date.parse(q.minute.params.end)-Date.parse(q.minute.params.start),3600000);
 assert.equal(Date.parse(q.results.params.end)-Date.parse(q.results.params.start),900000);
 assert.throws(()=>fixedQueries({...scope,edgeDataset:"x;SELECT"},ms));
});
test("inactive collection makes no binding calls and emits no alerts or metrics",async()=>{
 const r=await collectKeyless({active:false},{binding:{query(){throw Error("must not call")}}});
 assert.deepEqual(r,{active:false});
 const result=evaluateKeyless(r,cfg);
 assert.ok(result.findings.every(x=>x.status==="disabled"));assert.equal(result.events.length,0);assert.equal(result.metrics.stateBatch.timeSeries.length,0);
});
test("synthetic replay uses exact evaluator and six signals",async()=>{
 const r=await collectKeyless(scope,{binding,clock});
 const result=evaluateKeyless(r,{...cfg,scheduler,health});
 assert.deepEqual(result.findings.map(f=>[f.id,f.status]),[["minute_budget","unknown"],["day_budget","observed_below"],["edge_responses","observed_below"],["new_rotation","ok"],["scheduler","ok"],["health","ok"]]);
 assert.equal(result.metrics.stateBatch.timeSeries.length,10);
 assert.equal(result.metrics.heartbeatBatch.timeSeries.length,1);
});
test("retained lower-bound evidence cannot clear earlier issues",async()=>{
 const r=await collectKeyless(scope,{binding,clock});
 const result=evaluateKeyless(r,{...cfg,scheduler,health,prior:{day_budget:"critical",edge_responses:"warning",health:"critical"}});
 assert.equal(result.state.day_budget,"critical");assert.equal(result.state.edge_responses,"warning");
 assert.deepEqual(result.events.filter(e=>e.kind==="recovery"),[{id:"health",kind:"recovery"}]);
 assert.ok(!result.metrics.stateBatch.timeSeries.some(x=>x.metric.type.endsWith("/issue")&&["day_budget","edge_responses"].includes(x.metric.labels.signal)));
});
test("unknown on missing binding, rejection, deadline or malformed response",async()=>{
 let attempts=0;
 const r=await collectKeyless(scope,{clock,deadlineMs:25,binding:{query(){attempts++;return new Promise(()=>{});}}});
 assert.equal(attempts,4);assert.ok(Object.values(r.queries).every(q=>q.ok===false));
 const x=await collectKeyless(scope,{clock,binding:{query(){throw Error("private value");}}});
 assert.ok(!JSON.stringify(x).includes("private value"));
 assert.ok(evaluateKeyless(x,cfg).findings.every(f=>f.status==="unknown"));
});
test("bounds and duplicate, invalid result and rotation checks",()=>{
 for(const [k,r] of [["minute",{rows:1,data:[{bucket:1,units:601}]}],["day",{rows:1,data:[{bucket:1,units:0}]}],["results",{rows:1,data:[{category:"unknown_label",estimated_count:1}]}],["rotation",{rows:1,data:[{category:"accepted",last_new_rotation:"2026-02-30T08:00:00Z"}]}],["day",{rows:2,data:[{bucket:1,units:2},{bucket:1,units:3}]}],["minute",{rows:1,data:[]}]])assert.throws(()=>projectQuery(k,r,now));
 assert.deepEqual(projectQuery("results",{rows:1,data:[{category:"upstream_5xx",estimated_count:1.5,raw:"discard"}]},now).data,[{blob1:"upstream_5xx",estimated_count:1.5}]);
});
test("adverse or above-threshold evidence remains actionable",async()=>{
 const q=await collectKeyless(scope,{clock,binding:{query:async({query})=>query.includes("GROUP BY double5")?{rows:1,data:[{bucket:Math.floor(ms/86400000),units:500}]}:query.includes("GROUP BY blob1")?{rows:1,data:[{category:"upstream_5xx",estimated_count:2}]}:binding.query({query})}});
 const f=evaluateKeyless(q,{...cfg,scheduler,health:{checked_at:now,status:404,body_ok:false}}).findings;
 assert.equal(f.find(x=>x.id==="day_budget").status,"critical");assert.equal(f.find(x=>x.id==="edge_responses").status,"warning");assert.equal(f.find(x=>x.id==="health").status,"critical");
});
