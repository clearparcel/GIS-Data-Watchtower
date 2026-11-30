import test from "node:test";
import assert from "node:assert/strict";
import {renderMetrics,renderPolicyDraft} from "./managed-monitor-draft.mjs";
import {evaluate} from "./monitor.mjs";
const now="2026-11-30T11:10:00Z",project="sample-project",scope="isolated";
const ids=["minute_budget","day_budget","edge_responses","new_rotation","scheduler","health"];
const input=(statuses)=>ids.map((id,i)=>({id,status:statuses[i],observed:123,extra:"private fixture"}));
const options={now,project,scope};
test("active unknown signals become issues, never zero",()=>{
  const m=renderMetrics(evaluate({active:true},{now}),options);
  assert.equal(m.stateBatch.timeSeries.length,12);
  assert.equal(m.heartbeatBatch.timeSeries.length,1);
  assert.ok(m.stateBatch.timeSeries.filter(x=>x.metric.type.endsWith("/issue")).every(x=>x.points[0].value.int64Value==="1"));
});
test("sampled lower bounds do not write a recovery point",()=>{
  const m=renderMetrics(input(["observed_below","warning","observed_below","ok","critical","unknown"]),options);
  assert.equal(m.stateBatch.timeSeries.length,10);
  const issue=m.stateBatch.timeSeries.filter(x=>x.metric.type.endsWith("/issue"));
  assert.deepEqual(issue.map(x=>[x.metric.labels.signal,x.points[0].value.int64Value]),[["day_budget","1"],["new_rotation","0"],["scheduler","1"],["health","1"]]);
  assert.equal(JSON.stringify(m).includes("private fixture"),false);
  assert.equal(JSON.stringify(m).includes("observed"),false);
  assert.equal(new Set(m.stateBatch.timeSeries.map(x=>JSON.stringify(x.metric))).size,m.stateBatch.timeSeries.length);
});
test("inactive and mixed scope cannot emit misleading points",()=>{
  assert.deepEqual(renderMetrics(evaluate({active:false},{now}),options),{stateBatch:{timeSeries:[]},heartbeatBatch:{timeSeries:[]}});
  assert.throws(()=>renderMetrics(input(["disabled","ok","ok","ok","ok","ok"]),options),/mixed/);
});
test("policy drafts remain disabled, bounded, and separate",()=>{
  const c="projects/sample-project/notificationChannels/123";
  const a=renderPolicyDraft({project,scope,channel:c}),b=renderPolicyDraft({project,scope:"proposed-production",channel:c});
  assert.equal(a.mode,"DRAFT_NOT_APPLIED");assert.equal(a.descriptors.length,3);assert.equal(a.policies.length,2);
  assert.ok(a.policies.every(x=>x.enabled===false&&x.notificationChannels[0]===c&&x.alertStrategy.notificationPrompts.length===1&&x.alertStrategy.notificationPrompts[0]==="OPENED"));
  assert.equal(a.policies[0].conditions[0].conditionThreshold.evaluationMissingData,"EVALUATION_MISSING_DATA_NO_OP");
  assert.equal(a.policies[1].conditions[0].conditionAbsent.duration,"900s");
  assert.ok(a.descriptors.every(x=>!b.descriptors.some(y=>y.type===x.type)));
  assert.throws(()=>renderPolicyDraft({project,scope,channel:"projects/other-project/notificationChannels/123"}));
});
test("reject malformed or unauthorized configuration shape",()=>{
  for(const opts of [{...options,project:"bad/project"},{...options,scope:"arbitrary"},{...options,now:"2026-02-30T00:00:00Z"}])
    assert.throws(()=>renderMetrics(input(["ok","ok","ok","ok","ok","ok"]),opts));
});
