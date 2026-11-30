import test from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {DatabaseSync} from "node:sqlite";
import {TestLedger,deliverTest} from "./monitor-ledger.mjs";
const t=Date.parse("2026-11-30T08:10:00Z");
const iso=n=>new Date(t+n*60000).toISOString();
const q=(data,n)=>({ok:true,read_at:iso(n),rows:data.length,data});
function snapshot(n,status=503){
  const m=Math.floor((t+n*60000)/60000),d=Math.floor((t+n*60000)/86400000);
  return {active:true,queries:{
    minute:q(Array.from({length:5},(_,i)=>({double4:m-3-i,"max(double2)":1})),n),
    day:q([{double5:d,"max(double3)":1}],n),
    results:q([{blob1:"upstream_2xx",estimated_count:1}],n),
    rotation:q([{blob2:"accepted",last_new_rotation:iso(n-2)}],n)
  },scheduler:{ok:true,read_at:iso(n),data:[{finished_at:iso(n-2),http_status:204}]},
  health:{checked_at:iso(n),status,body_ok:status===200}};
}
async function isolated(fn){
  const dir=await mkdtemp(join(tmpdir(),"watchtower-edge-ledger-")),path=join(dir,"test.sqlite");
  try{await fn(path);}finally{await rm(dir,{recursive:true,force:true});}
}
test("atomic enqueue survives reopen and deduplicates observations and unchanged problems",async()=>isolated(async path=>{
  let l=new TestLedger(path,"test-restart");
  try{
    assert.deepEqual(l.enqueue(snapshot(0),{now:iso(0)}).events,[{id:"health",kind:"critical"}]);
  }finally{l.close();}
  l=new TestLedger(path,"test-restart");
  try{
    assert.equal(l.enqueue(snapshot(0),{now:iso(0)}).status,"replayed");
    assert.deepEqual(l.enqueue(snapshot(1),{now:iso(1)}).events,[]);
    assert.throws(()=>l.enqueue(snapshot(0),{now:iso(0)}),/out-of-order/);
    assert.equal(l.list().length,1);assert.equal(l.list()[0].status,"queued");
    assert.deepEqual(l.enqueue(snapshot(2,200),{now:iso(2)}).events,[{id:"health",kind:"recovery"}]);
    assert.equal(l.list().length,2);
  }finally{l.close();}
}));
test("two connections cannot claim the same batch; interrupted claim stays held",async()=>isolated(async path=>{
  const a=new TestLedger(path,"test-claim"),b=new TestLedger(path,"test-claim");
  let id;
  try{
    a.enqueue(snapshot(0),{now:iso(0)});
    assert.equal(a.claim(iso(1)).status,"not_requested");
    const c=a.claim(iso(1),{confirmTest:true});id=c.id;assert.equal(c.status,"claimed");
    assert.equal(b.claim(iso(1),{confirmTest:true}).status,"held");
    assert.throws(()=>b.settle(c.id,"wrong",{confirmed:true,now:iso(1)}));
  }finally{a.close();b.close();}
  const l=new TestLedger(path,"test-claim");
  try{
    assert.equal(l.claim(iso(2),{confirmTest:true}).status,"held");
    assert.throws(()=>l.reconcile(id,{confirmedDelivered:false,now:iso(2)}));
    assert.equal(l.reconcile(id,{confirmedDelivered:true,confirmOperator:true,now:iso(2)}).status,"sent");
    assert.equal(l.acknowledge(id,{confirmOperator:true,now:iso(3)}).status,"acknowledged");
    assert.equal(l.claim(iso(3),{confirmTest:true}).status,"empty");
  }finally{l.close();}
}));
test("explicit test delivery records failure and recovery, and requires operator acknowledgement",async()=>isolated(async path=>{
  const l=new TestLedger(path,"test-notification"),received=[];
  try{
    const receiver=async digest=>{received.push(digest);return true;};
    l.enqueue(snapshot(0),{now:iso(0)});
    assert.equal((await deliverTest(l,{now:()=>iso(1),receiver})).status,"not_requested");
    const first=await deliverTest(l,{now:()=>iso(1),confirmTest:true,receiver});
    assert.equal(first.status,"sent");assert.equal(received.length,1);
    assert.throws(()=>l.acknowledge(first.id,{now:iso(1)}));
    l.acknowledge(first.id,{now:iso(1),confirmOperator:true});
    l.enqueue(snapshot(2,200),{now:iso(2)});
    const second=await deliverTest(l,{now:()=>iso(3),confirmTest:true,receiver});
    assert.equal(second.status,"sent");
    assert.equal((await deliverTest(l,{now:()=>iso(3),confirmTest:true,receiver})).status,"empty");
    assert.deepEqual(received.map(x=>x.body.split("\n").at(-1)),["health: critical","health: recovery"]);
    assert.ok(received.every(x=>x.subject.startsWith("TEST - ")));
  }finally{l.close();}
}));
test("uncertain receiver outcome holds subsequent delivery; no retry or false acknowledgement",async()=>isolated(async path=>{
  let l=new TestLedger(path,"test-uncertain"),calls=0,id;
  try{
    l.enqueue(snapshot(0),{now:iso(0)});
    const r=await deliverTest(l,{now:()=>iso(1),confirmTest:true,receiver:async()=>{calls++;throw Error("fixture");}});
    assert.equal(r.status,"ambiguous");id=r.id;
    assert.throws(()=>l.acknowledge(id,{now:iso(1),confirmOperator:true}));
    l.enqueue(snapshot(2,200),{now:iso(2)});
  }finally{l.close();}
  l=new TestLedger(path,"test-uncertain");
  try{
    assert.equal((await deliverTest(l,{now:()=>iso(3),confirmTest:true,receiver:async()=>{calls++;return true;}})).status,"held");
    assert.equal(calls,1);
    assert.equal(l.reconcile(id,{confirmedDelivered:false,confirmOperator:true,now:iso(3)}).status,"discarded");
    assert.equal(l.list()[0].status,"discarded");
  }finally{l.close();}
}));
test("disabled and stale queues do not send; ledger is scope-bound and rejects unrelated databases",async()=>isolated(async path=>{
  let l=new TestLedger(path,"test-bounds");
  try{
    l.enqueue(snapshot(0),{now:iso(0)});
    l.enqueue({active:false},{now:iso(1)});
    assert.equal(l.claim(iso(2),{confirmTest:true}).status,"disabled");
    l.enqueue(snapshot(1442),{now:iso(1442)});
    assert.equal(l.claim(iso(1443),{confirmTest:true}).status,"stale_held");
  }finally{l.close();}
  assert.throws(()=>new TestLedger(path,"production"),/isolated/);
  assert.throws(()=>new TestLedger(path,"test-other"),/mismatch/);
  const other=join(path,"..","other.sqlite"),db=new DatabaseSync(other);
  db.exec("CREATE TABLE unrelated (id INTEGER)");db.close();
  assert.throws(()=>new TestLedger(other,"test-bounds"),/schema/);
}));


test("operator can discard an expired queued batch without dropping later work",async()=>isolated(async path=>{
  const l=new TestLedger(path,"test-stale-discard");
  try{
    l.enqueue(snapshot(0),{now:iso(0)});
    l.enqueue(snapshot(1442,200),{now:iso(1442)});
    const old=l.list()[0].id,newer=l.list()[1].id;
    assert.equal(l.claim(iso(1443),{confirmTest:true}).status,"stale_held");
    assert.throws(()=>l.discardStale(old,{now:iso(1443)}));
    assert.throws(()=>l.discardStale(newer,{now:iso(1443),confirmOperator:true}),/not an expired/);
    assert.equal(l.discardStale(old,{now:iso(1443),confirmOperator:true}).status,"discarded");
    const c=l.claim(iso(1443),{confirmTest:true});assert.equal(c.status,"claimed");assert.equal(c.id,newer);
    l.settle(c.id,c.claim,{confirmed:true,now:iso(1443)});
    assert.deepEqual(l.list().map(b=>b.status),["discarded","sent"]);
  }finally{l.close();}
}));
